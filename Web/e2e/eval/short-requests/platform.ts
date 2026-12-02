// The platform as the evaluation scripts see it (W14.4 short requests, W15.1 writer dev set): the gateway API, the
// requirements writer's event stream, the `usage.recorded` / `ai.job.*` events on RabbitMQ, and the docker compose
// commands that purge LiteLLM's cache, raise an account's quota or restart the AI service with other settings.
import { execFileSync } from 'node:child_process'
import { existsSync, readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import amqp from 'amqplib'
import { parseSse, WEB, type Change, type JobStep } from './lib'

export const PASSWORD = 'correct horse battery staple'
export const INFRA_JOB_ERRORS = new Set(['model-error', 'model-timeout', 'collab-unavailable', 'interrupted'])
export const INFRA_WRITER_ERRORS = new Set(['model-error', 'model-timeout', 'stream-lost', 'internal', 'network'])

export type PlatformOptions = {
  gateway: string
  compose: string[]
  quotaLimit: number
}

export type Usage = {
  userId: string
  projectId: string
  jobId: string | null
  step: string
  attempt: number
  requestedModel: string | null
  model: string
  tokensIn: number
  tokensOut: number
  latencyMs: number
  status: string
  outcome: string | null
  errorCode: string | null
  cacheHit: boolean
  fallback: boolean
}

export type Job = {
  id: string
  status: string
  error: { code: string } | null
  warnings: unknown[] | null
  changeSet: (Change & { name?: string })[] | null
  createdAt: string
  startedAt: string | null
  finishedAt: string | null
  steps: JobStep[]
}

export type DraftDone = {
  text: string
  words: number
  model: string
  tokensIn: number
  tokensOut: number
  warnings: { code: string }[]
  /** From writer-1.1 (W15.1) on: the draft prompt the service ran, and what its self-check did (null: none ran). */
  promptVersion?: string
  check?: { outcome: string; reason: string | null } | null
}
export type DraftResult = { ok: true; done: DraftDone; resets: number } | { ok: false; code: string; resets: number }

/** Writer steps of `usage.recorded`: clarify, the draft and writer-1.1's self-check of the draft. */
export const WRITER_STEPS = new Set(['clarify', 'draft', 'draft_check'])

export function readEnv(): Record<string, string> {
  const file = join(WEB, 'infra', '.env')
  if (!existsSync(file)) return {}
  return Object.fromEntries(
    readFileSync(file, 'utf8')
      .split(/\r?\n/)
      .filter((line) => line && !line.startsWith('#') && line.includes('='))
      .map((line) => [line.slice(0, line.indexOf('=')), line.slice(line.indexOf('=') + 1)]),
  )
}

/** The broker of the stack on this machine, with the credentials of infra/.env. */
export function defaultRabbitUrl(): string {
  const env = readEnv()
  return `amqp://${encodeURIComponent(env.RABBITMQ_USER ?? 'uml')}:${encodeURIComponent(env.RABBITMQ_PASSWORD ?? '')}@localhost:5672`
}

export const sleep = (ms: number) => new Promise<void>((wake) => setTimeout(wake, ms))

export class Platform {
  constructor(private readonly options: PlatformOptions) {}

  private composeArgs(extra: string[] = []): string[] {
    return [...[...this.options.compose, ...extra].flatMap((file) => ['-f', file]), '--env-file', 'infra/.env']
  }

  docker(args: string[], extraFiles: string[] = []): string {
    return execFileSync('docker', ['compose', ...this.composeArgs(extraFiles), ...args], { cwd: WEB, encoding: 'utf8' })
  }

  /** LiteLLM caches in Redis and in memory: both go, so no answer of an earlier arm can be replayed. */
  purgeCache(): void {
    this.docker([
      'exec',
      '-T',
      'redis',
      'sh',
      '-c',
      `redis-cli --scan --pattern 'litellm.cache:*' | xargs -r redis-cli del`,
    ])
    this.docker(['up', '-d', '--wait', '--force-recreate', '--no-deps', 'litellm'])
  }

  /** 60 generations and their writer calls are far beyond the default daily quota of one account. */
  raiseQuota(userId: string): void {
    this.docker(['exec', '-T', 'redis', 'redis-cli', 'SET', `quota:limit:${userId}`, String(this.options.quotaLimit)])
  }

  /**
   * Recreates the AI service with these environment variables on top of the compose files (a temporary override
   * file, so the tracked compose files stay as they are); `null` recreates it with the compose files alone, which
   * restores the defaults. Jobs still running in the service are interrupted.
   */
  recreateAi(environment: Record<string, string> | null): void {
    const extra: string[] = []
    if (environment) {
      const file = join(tmpdir(), `uml-eval-ai-override-${process.pid}.yml`)
      const lines = Object.entries(environment).map(([key, value]) => `      ${key}: ${JSON.stringify(value)}`)
      writeFileSync(file, ['services:', '  ai:', '    environment:', ...lines, ''].join('\n'))
      extra.push(file)
    }
    this.docker(['up', '-d', '--wait', '--force-recreate', '--no-deps', 'ai'], extra)
  }

  /**
   * The gateway limits each account's AI calls per second (`rate-limited`, 429): wait as long as it says and ask
   * again. A 429 for the quota (`quota-exceeded`) is an answer, not a reason to wait.
   */
  private async fetchPolitely(url: string, init: RequestInit): Promise<Response> {
    for (let attempt = 0; ; attempt++) {
      const response = await fetch(url, init)
      if (response.status !== 429 || attempt === 10) return response
      const problem = (await response
        .clone()
        .json()
        .catch(() => null)) as { type?: string } | null
      if (!problem?.type?.endsWith('/rate-limited')) return response
      await sleep(Math.max(Number(response.headers.get('retry-after') ?? 1), 1) * 1000)
    }
  }

  async call<T>(token: string | null, method: string, path: string, body?: unknown): Promise<T> {
    const response = await this.fetchPolitely(`${this.options.gateway}${path}`, {
      method,
      headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
    if (!response.ok)
      throw new HttpError(response.status, `${method} ${path} → ${response.status} ${await response.text()}`)
    const type = response.headers.get('content-type') ?? ''
    return (type.includes('json') ? await response.json() : await response.text()) as T
  }

  logIn(email: string): Promise<string> {
    return this.call<{ accessToken: string }>(null, 'POST', '/api/auth/login', { email, password: PASSWORD }).then(
      (answer) => answer.accessToken,
    )
  }

  async draft(token: string, body: unknown): Promise<DraftResult> {
    let resets = 0
    let response: Response
    try {
      response = await this.fetchPolitely(`${this.options.gateway}/api/ai/requirements/draft`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream', Authorization: `Bearer ${token}` },
        body: JSON.stringify(body),
        signal: AbortSignal.timeout(10 * 60_000),
      })
    } catch {
      return { ok: false, code: 'network', resets }
    }
    if (!response.ok || !response.body) return { ok: false, code: `http-${response.status}`, resets }
    const decoder = new TextDecoder()
    let buffer = ''
    try {
      for await (const chunk of response.body) {
        buffer += decoder.decode(chunk as Uint8Array, { stream: true })
        const parsed = parseSse(buffer)
        buffer = parsed.rest
        for (const event of parsed.events) {
          const data = JSON.parse(event.data) as Record<string, unknown>
          if (event.event === 'reset') resets++
          else if (event.event === 'done') return { ok: true, done: data as unknown as DraftDone, resets }
          else if (event.event === 'error') return { ok: false, code: String(data.code ?? 'internal'), resets }
        }
      }
    } catch {
      return { ok: false, code: 'stream-lost', resets }
    }
    return { ok: false, code: 'stream-lost', resets }
  }
}

export class HttpError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message)
  }
}

/** The platform's events for this script's account, collected as they arrive. */
export class Events {
  readonly usage: Usage[] = []
  readonly ends = new Map<string, { status: string; errorCode: string | null }>()
  userId = ''

  async start(url: string): Promise<() => Promise<void>> {
    const connection = await amqp.connect(url)
    const channel = await connection.createChannel()
    await channel.assertExchange('uml.events', 'topic', { durable: true })
    const { queue } = await channel.assertQueue('', { exclusive: true, autoDelete: true })
    await channel.bindQueue(queue, 'uml.events', 'usage.recorded')
    await channel.bindQueue(queue, 'uml.events', 'ai.job.#')
    await channel.consume(queue, (message) => {
      if (!message) return
      const event = JSON.parse(message.content.toString('utf8')) as { type: string; payload: Record<string, unknown> }
      if (event.payload.userId === this.userId) {
        if (event.type === 'usage.recorded') this.usage.push(event.payload as unknown as Usage)
        else if (['ai.job.succeeded', 'ai.job.failed', 'ai.job.cancelled'].includes(event.type)) {
          this.ends.set(event.payload.jobId as string, {
            status: event.type.slice('ai.job.'.length),
            errorCode: (event.payload.errorCode as string | null) ?? null,
          })
        }
      }
      channel.ack(message)
    })
    return async () => {
      await channel.close()
      await connection.close()
    }
  }

  async waitForEnd(jobId: string, minutes: number): Promise<void> {
    const deadline = Date.now() + minutes * 60_000
    while (!this.ends.has(jobId)) {
      if (Date.now() > deadline) throw new Error(`job ${jobId} still running after ${minutes} min`)
      await sleep(500)
    }
  }
}

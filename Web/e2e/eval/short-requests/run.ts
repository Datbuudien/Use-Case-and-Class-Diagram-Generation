/**
 * The short-request experiment of W14 (protocol: Web/docs/measurements/2026-11-30-short-requests-protocol.md).
 *
 * Arms, run one after another over the 20 requests of requests.json, LiteLLM's cache purged before each arm:
 *   direct          the short request is the prompt of the generate job, as it is;
 *   writer          (A)   POST /api/ai/requirements/draft without answers; the draft, unchanged, is the prompt;
 *   clarify-writer  (A+B) POST …/clarify, answers from the request's answer sheet (rule in lib.answerQuestions),
 *                         then the draft with those answers; the draft, unchanged, is the prompt.
 * A writer that fails (no usable draft) leaves the short request as the prompt (`promptSource` short-fallback). Each
 * request and arm gets its own project; the job generates both diagrams with the fine-tuned model. A run that fails
 * for the infrastructure (model-error, model-timeout, a dropped stream, HTTP 5xx) is repeated once.
 *
 * Every figure comes from the platform: the job and its steps (GET /api/ai/jobs/{id}), the `usage.recorded` events on
 * RabbitMQ (writer and model calls, latency, tokens, cache hits), the job's change set (element counts). The writer's
 * wall time is this script's clock around the clarify and draft calls.
 *
 *   npm run model:url -- https://<tunnel>.trycloudflare.com     # both models, see the README
 *   npx tsx eval/short-requests/run.ts --label uml-qwen3-8b-v1.1 --config kaggle-t4x2-tunnel
 *
 * Rows are appended as each run ends, so a broken run resumes where it stopped: run the same command with the same
 * --label and --day. Writes Web/docs/measurements/<day>-short-requests-<label>-{jobs,writer,calls}.csv and the
 * PlantUML of every generated diagram in …-diagrams/. Exit code 2 when any model call came from LiteLLM's cache.
 */
import { randomUUID } from 'node:crypto'
import { execFileSync } from 'node:child_process'
import { existsSync, readFileSync } from 'node:fs'
import { appendFile, mkdir, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import amqp from 'amqplib'
import {
  answerQuestions,
  ARMS,
  diagramMetrics,
  elementCounts,
  loadRequests,
  MEASUREMENTS,
  parseSse,
  PROTOCOL_DIR,
  readTable,
  toCsv,
  WEB,
  wordCount,
  type Answer,
  type Arm,
  type Cell,
  type Change,
  type JobStep,
  type Question,
  type ShortRequest,
} from './lib'

const PASSWORD = 'correct horse battery staple'
const INFRA_JOB_ERRORS = new Set(['model-error', 'model-timeout', 'collab-unavailable', 'interrupted'])
const INFRA_WRITER_ERRORS = new Set(['model-error', 'model-timeout', 'stream-lost', 'internal', 'network'])

type Options = {
  gateway: string
  rabbit: string
  label: string
  config: string
  day: string
  arms: Arm[]
  only: Set<string> | null
  compose: string[]
  purge: boolean
  quotaLimit: number
  jobTimeoutMinutes: number
}

type Usage = {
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

type Job = {
  id: string
  status: string
  error: { code: string } | null
  warnings: unknown[] | null
  changeSet: Change[] | null
  createdAt: string
  startedAt: string | null
  finishedAt: string | null
  steps: JobStep[]
}

type DraftDone = {
  text: string
  words: number
  model: string
  tokensIn: number
  tokensOut: number
  warnings: { code: string }[]
}
type DraftResult = { ok: true; done: DraftDone; resets: number } | { ok: false; code: string; resets: number }

function readEnv(): Record<string, string> {
  const file = join(WEB, 'infra', '.env')
  if (!existsSync(file)) return {}
  return Object.fromEntries(
    readFileSync(file, 'utf8')
      .split(/\r?\n/)
      .filter((line) => line && !line.startsWith('#') && line.includes('='))
      .map((line) => [line.slice(0, line.indexOf('=')), line.slice(line.indexOf('=') + 1)]),
  )
}

function parseOptions(argv: string[]): Options {
  const value = (name: string, fallback: string): string => {
    const index = argv.indexOf(`--${name}`)
    return index === -1 ? fallback : (argv[index + 1] ?? fallback)
  }
  const env = readEnv()
  const arms = value('arms', ARMS.join(',')).split(',') as Arm[]
  for (const arm of arms) if (!ARMS.includes(arm)) throw new Error(`unknown arm ${arm}; arms are ${ARMS.join(', ')}`)
  const only = value('requests', '')
  return {
    gateway: value('gateway', process.env.E2E_GATEWAY_URL ?? 'http://localhost:8080'),
    rabbit: value(
      'rabbit',
      `amqp://${encodeURIComponent(env.RABBITMQ_USER ?? 'uml')}:${encodeURIComponent(env.RABBITMQ_PASSWORD ?? '')}@localhost:5672`,
    ),
    label: value('label', 'model'),
    config: value('config', 'unspecified'),
    day: value('day', new Date().toISOString().slice(0, 10)),
    arms,
    only: only ? new Set(only.split(',')) : null,
    // The e2e stack needs its overlay too, or recreating LiteLLM would point it at the real model.
    compose: value('compose', 'infra/docker-compose.yml').split(','),
    purge: !argv.includes('--no-purge'),
    quotaLimit: Number(value('quota-limit', '100000000')),
    jobTimeoutMinutes: Number(value('job-timeout-minutes', '20')),
  }
}

const sleep = (ms: number) => new Promise<void>((wake) => setTimeout(wake, ms))

class Platform {
  constructor(private readonly options: Options) {}

  private composeArgs(): string[] {
    return [...this.options.compose.flatMap((file) => ['-f', file]), '--env-file', 'infra/.env']
  }

  docker(args: string[]): string {
    return execFileSync('docker', ['compose', ...this.composeArgs(), ...args], { cwd: WEB, encoding: 'utf8' })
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

class HttpError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message)
  }
}

/** The platform's events for this script's account, collected as they arrive. */
class Events {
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

type RunOutcome = { jobRow: Cell[]; writerRow: Cell[] | null; calls: Usage[]; infraFailure: string | null }

const JOB_HEADER = [
  'label',
  'config',
  'requestId',
  'language',
  'arm',
  'infraRetries',
  'projectId',
  'jobId',
  'promptSource',
  'promptWords',
  'status',
  'errorCode',
  'ucSchemaValidFirst',
  'ucLintCleanFirst',
  'ucRepairRounds',
  'ucRejected',
  'classSchemaValidFirst',
  'classLintCleanFirst',
  'classRepairRounds',
  'classRejected',
  'schemaValidFirst',
  'lintCleanNoRepair',
  'repairRounds',
  'warnings',
  'actors',
  'useCases',
  'ucRelations',
  'classes',
  'classRelations',
  'constraints',
  'totalElements',
  'jobModelCalls',
  'jobModelMs',
  'jobTotalMs',
  'writerCalls',
  'writerModelMs',
  'writerTokensIn',
  'writerTokensOut',
  'writerWallMs',
  'timeToDiagramMs',
  'questions',
  'answered',
  'cacheHits',
  'fallbackCalls',
  'requestsSha256',
  'startedAt',
]
const WRITER_HEADER = [
  'label',
  'requestId',
  'language',
  'arm',
  'projectId',
  'questions',
  'answers',
  'clarifyWallMs',
  'clarifyError',
  'draftWallMs',
  'draftOutcome',
  'draftResets',
  'draftWords',
  'draftWarnings',
  'draftModel',
  'draftTokensIn',
  'draftTokensOut',
  'draftText',
]
const CALL_HEADER = [
  'label',
  'requestId',
  'arm',
  'projectId',
  'jobId',
  'step',
  'attempt',
  'outcome',
  'status',
  'errorCode',
  'requestedModel',
  'model',
  'fallback',
  'cacheHit',
  'tokensIn',
  'tokensOut',
  'latencyMs',
]

async function runOne(
  platform: Platform,
  events: Events,
  options: Options,
  account: { email: string },
  request: ShortRequest,
  arm: Arm,
  infraRetries: number,
  requestsSha256: string,
  diagramsDir: string,
): Promise<RunOutcome> {
  const startedAt = new Date().toISOString()
  const token = await platform.logIn(account.email)
  const project = await platform.call<{ id: string }>(token, 'POST', '/api/projects', {
    name: `short ${request.id} ${arm}`,
  })
  let prompt = request.text
  let promptSource = 'short'
  let questions: Question[] = []
  let answers: Answer[] = []
  let writerWallMs = 0
  let writerRow: Cell[] | null = null
  let infraFailure: string | null = null

  if (arm !== 'direct') {
    let clarifyWallMs: number | null = null
    let clarifyError: string | null = null
    if (arm === 'clarify-writer') {
      const started = Date.now()
      try {
        const answer = await platform.call<{ questions: Question[] }>(token, 'POST', '/api/ai/requirements/clarify', {
          projectId: project.id,
          prompt: request.text,
          language: request.language,
        })
        questions = answer.questions
        answers = answerQuestions(questions, request.answers)
      } catch (error) {
        clarifyError = error instanceof HttpError ? `http-${error.status}` : 'network'
        if (!(error instanceof HttpError) || error.status >= 500) infraFailure = `clarify ${clarifyError}`
      }
      clarifyWallMs = Date.now() - started
      writerWallMs += clarifyWallMs
    }
    const started = Date.now()
    const draft = await platform.draft(token, {
      projectId: project.id,
      prompt: request.text,
      language: request.language,
      ...(answers.length > 0
        ? { answers: answers.map(({ questionId, question, answer }) => ({ questionId, question, answer })) }
        : {}),
    })
    const draftWallMs = Date.now() - started
    writerWallMs += draftWallMs
    if (draft.ok) {
      prompt = draft.done.text
      promptSource = 'draft'
    } else {
      promptSource = 'short-fallback'
      if (INFRA_WRITER_ERRORS.has(draft.code) || /^http-5/.test(draft.code)) infraFailure ??= `draft ${draft.code}`
    }
    writerRow = [
      options.label,
      request.id,
      request.language,
      arm,
      project.id,
      JSON.stringify(questions),
      JSON.stringify(answers),
      clarifyWallMs,
      clarifyError,
      draftWallMs,
      draft.ok ? 'ok' : draft.code,
      draft.resets,
      draft.ok ? draft.done.words : null,
      draft.ok ? draft.done.warnings.map((w) => w.code).join(' ') : null,
      draft.ok ? draft.done.model : null,
      draft.ok ? draft.done.tokensIn : null,
      draft.ok ? draft.done.tokensOut : null,
      draft.ok ? draft.done.text : null,
    ]
  }

  const { jobId } = await platform.call<{ jobId: string }>(token, 'POST', '/api/ai/jobs', {
    projectId: project.id,
    task: 'generate',
    prompt,
    language: request.language,
    targets: ['usecase', 'class'],
  })
  await events.waitForEnd(jobId, options.jobTimeoutMinutes)
  // The job's last usage event is published before its end event; a moment more for the broker.
  await sleep(1500)
  const job = await platform.call<Job>(await platform.logIn(account.email), 'GET', `/api/ai/jobs/${jobId}`)
  const errorCode = job.error?.code ?? null
  if (errorCode && INFRA_JOB_ERRORS.has(errorCode)) infraFailure ??= `job ${errorCode}`

  const changeSet = job.changeSet ?? []
  if (job.status === 'succeeded') {
    const diagramIds = new Map<string, string>()
    for (const change of changeSet)
      if (change.diagramId && !diagramIds.has(change.diagram)) diagramIds.set(change.diagram, change.diagramId)
    for (const [kind, diagramId] of diagramIds) {
      try {
        const text = await platform.call<string>(token, 'POST', '/api/ai/export/plantuml', {
          projectId: project.id,
          diagramId,
        })
        await writeFile(join(diagramsDir, `${request.id}-${arm}-${kind}.puml`), text)
      } catch (error) {
        console.warn(`  PlantUML export of ${request.id} ${arm} ${kind} failed: ${String(error)}`)
      }
    }
  }

  const calls = events.usage.filter((u) => u.projectId === project.id)
  const jobCalls = calls.filter((u) => u.jobId === jobId)
  const writerCalls = calls.filter((u) => u.step === 'clarify' || u.step === 'draft')
  const usecase = diagramMetrics(job.steps, 'usecase')
  const klass = diagramMetrics(job.steps, 'class')
  const counts = elementCounts(changeSet)
  const jobTotalMs = job.finishedAt && job.createdAt ? Date.parse(job.finishedAt) - Date.parse(job.createdAt) : null
  const sum = (values: number[]) => values.reduce((a, b) => a + b, 0)
  const succeeded = job.status === 'succeeded'
  const jobRow: Cell[] = [
    options.label,
    options.config,
    request.id,
    request.language,
    arm,
    infraRetries,
    project.id,
    jobId,
    promptSource,
    wordCount(prompt),
    job.status,
    errorCode,
    usecase.schemaValidFirst,
    usecase.lintCleanFirst,
    usecase.repairRounds,
    usecase.rejected,
    klass.schemaValidFirst,
    klass.lintCleanFirst,
    klass.repairRounds,
    klass.rejected,
    usecase.schemaValidFirst && klass.schemaValidFirst,
    usecase.lintCleanFirst && klass.lintCleanFirst,
    usecase.repairRounds + klass.repairRounds,
    job.warnings?.length ?? 0,
    succeeded ? counts.actors : null,
    succeeded ? counts.useCases : null,
    succeeded ? counts.ucRelations : null,
    succeeded ? counts.classes : null,
    succeeded ? counts.classRelations : null,
    succeeded ? counts.constraints : null,
    succeeded ? counts.totalElements : null,
    jobCalls.length,
    sum(jobCalls.map((u) => u.latencyMs)),
    jobTotalMs,
    writerCalls.length,
    sum(writerCalls.map((u) => u.latencyMs)),
    sum(writerCalls.map((u) => u.tokensIn)),
    sum(writerCalls.map((u) => u.tokensOut)),
    writerWallMs,
    jobTotalMs === null ? null : writerWallMs + jobTotalMs,
    questions.length,
    answers.length,
    calls.filter((u) => u.cacheHit).length,
    calls.filter((u) => u.fallback).length,
    requestsSha256,
    startedAt,
  ]
  return { jobRow, writerRow, calls, infraFailure }
}

async function append(file: string, header: string[], rows: Cell[][]): Promise<void> {
  if (rows.length === 0) return
  if (!existsSync(file)) await writeFile(file, toCsv([header]))
  await appendFile(file, toCsv(rows))
}

async function main(): Promise<void> {
  const options = parseOptions(process.argv.slice(2))
  const { requests, sha256, protocol } = loadRequests()
  const protocolText = readFileSync(join(PROTOCOL_DIR, protocol), 'utf8')
  if (!protocolText.includes(sha256)) {
    throw new Error(`requests.json (SHA-256 ${sha256}) is not the file ${protocol} fixed: the protocol comes first`)
  }
  const selected = requests.filter((r) => options.only === null || options.only.has(r.id))
  const base = join(MEASUREMENTS, `${options.day}-short-requests-${options.label}`)
  const files = { jobs: `${base}-jobs.csv`, writer: `${base}-writer.csv`, calls: `${base}-calls.csv` }
  const diagramsDir = `${base}-diagrams`
  await mkdir(diagramsDir, { recursive: true })
  const done = new Set(
    existsSync(files.jobs) ? readTable(readFileSync(files.jobs, 'utf8')).map((r) => `${r.requestId}:${r.arm}`) : [],
  )
  if (done.size > 0) console.log(`Resuming ${base}: ${done.size} runs already recorded`)

  const platform = new Platform(options)
  const events = new Events()
  const stop = await events.start(options.rabbit)
  const runId = randomUUID().slice(0, 8)
  const account = { email: `short-requests-${runId}@uml.local` }
  const { id: userId } = await platform.call<{ id: string }>(null, 'POST', '/api/auth/register', {
    ...account,
    password: PASSWORD,
    displayName: `Short requests ${runId}`,
  })
  events.userId = userId
  platform.raiseQuota(userId)

  let cacheHits = 0
  try {
    for (const arm of options.arms) {
      const todo = selected.filter((r) => !done.has(`${r.id}:${arm}`))
      if (todo.length === 0) continue
      if (options.purge) {
        console.log(`Purging LiteLLM's cache before arm ${arm}`)
        platform.purgeCache()
      }
      for (const request of todo) {
        let outcome: RunOutcome | null = null
        for (let retries = 0; retries <= 1; retries++) {
          const started = Date.now()
          outcome = await runOne(platform, events, options, account, request, arm, retries, sha256, diagramsDir)
          const row = Object.fromEntries(JOB_HEADER.map((h, i) => [h, outcome!.jobRow[i]]))
          console.log(
            `${arm} ${request.id}: ${row.status}${row.errorCode ? ` (${row.errorCode})` : ''}, prompt ${row.promptSource} ${row.promptWords} words, ${row.totalElements ?? '-'} elements, ${Math.round((Date.now() - started) / 1000)} s`,
          )
          if (!outcome.infraFailure || retries === 1) break
          console.warn(
            `  infrastructure failure (${outcome.infraFailure}); trying ${request.id} ${arm} once more in 30 s`,
          )
          await sleep(30_000)
        }
        const result = outcome!
        cacheHits += result.calls.filter((u) => u.cacheHit).length
        await append(files.jobs, JOB_HEADER, [result.jobRow])
        if (result.writerRow) await append(files.writer, WRITER_HEADER, [result.writerRow])
        await append(
          files.calls,
          CALL_HEADER,
          result.calls.map((u) => [
            options.label,
            request.id,
            arm,
            u.projectId,
            u.jobId,
            u.step,
            u.attempt,
            u.outcome,
            u.status,
            u.errorCode,
            u.requestedModel,
            u.model,
            u.fallback,
            u.cacheHit,
            u.tokensIn,
            u.tokensOut,
            u.latencyMs,
          ]),
        )
      }
    }
  } finally {
    await stop()
  }
  console.log(`Wrote ${files.jobs}, ${files.writer}, ${files.calls} and ${diagramsDir}/`)
  console.log(`Next: npx tsx eval/short-requests/summarize.ts --label ${options.label} --day ${options.day}`)
  if (cacheHits > 0) {
    console.warn(`WARNING: ${cacheHits} model calls were answered from LiteLLM's cache — the arms are not independent.`)
    process.exitCode = 2
  }
}

main().catch((error: unknown) => {
  console.error(error)
  process.exit(1)
})

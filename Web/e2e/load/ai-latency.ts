/**
 * End-to-end latency of AI jobs with a real model (PLAN §9.3): p50/p95 of a whole generate and a whole edit, and of
 * each model call, measured from the usage events the platform publishes — not from this script's clock.
 *
 * For every sample of ml/schema/samples (11 requirement texts, each different, so LiteLLM's cache never answers) it
 * generates both diagrams into a fresh project through the gateway, then asks for one edit of the use case diagram.
 * A queue bound to the `uml.events` exchange collects `usage.recorded` and `ai.job.*` of this run's account; cache
 * hits are reported but left out of the latency figures.
 *
 * The platform must be running with the model behind LiteLLM (`npm run stack:up`, then `npm run model:url -- <URL>`
 * for a Kaggle tunnel). RabbitMQ is reached on localhost:5672 with the credentials of infra/.env.
 *
 *   npx tsx load/ai-latency.ts --label uml-qwen3-8b-v1.1 --config kaggle-t4
 *   npx tsx load/ai-latency.ts --label qwen3-4b --config kaggle-t4 --samples 4
 *
 * Writes Web/docs/measurements/<date>-ai-latency-<label>-calls.csv (one row per model call), -jobs.csv (one row per
 * job) and appends one row per job kind to <date>-ai-latency-summary.csv.
 *
 * A job's duration is the service's own: from creation to the end of the apply, so it includes the time the job
 * waited in the queue. Jobs here run one after another, so that wait is near zero.
 */
import { randomUUID } from 'node:crypto'
import { existsSync, readFileSync, readdirSync } from 'node:fs'
import { appendFile, mkdir, writeFile } from 'node:fs/promises'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import amqp from 'amqplib'

const HERE = dirname(fileURLToPath(import.meta.url))
const WEB = join(HERE, '..', '..')
const MEASUREMENTS = join(WEB, 'docs', 'measurements')
const SAMPLES = join(WEB, '..', 'ml', 'schema', 'samples')
const PASSWORD = 'correct horse battery staple'
/** The AI route allows 2 requests a second per account; a pause keeps a run from tripping it. */
const PAUSE_MS = 1500

type Options = { gateway: string; rabbit: string; label: string; config: string; samples: number; edit: boolean }

type Usage = {
  userId: string
  jobId: string
  step: string
  attempt: number
  model: string
  requestedModel: string
  tokensIn: number
  tokensOut: number
  latencyMs: number
  status: string
  outcome: string | null
  cacheHit: boolean
  fallback: boolean
  errorCode: string | null
}
type JobEnd = {
  jobId: string
  userId: string
  task: string
  status: string
  durationMs: number | null
  totalTokensIn: number
  totalTokensOut: number
  repairRounds: number
  errorCode: string | null
}

const sleep = (ms: number) => new Promise<void>((wake) => setTimeout(wake, ms))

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

function positive(text: string): number {
  const number = Number(text)
  if (!Number.isInteger(number) || number < 1) throw new Error(`--samples needs a whole number above 0, not ${text}`)
  return number
}

function parseOptions(argv: string[]): Options {
  const value = (name: string, fallback: string): string => {
    const index = argv.indexOf(`--${name}`)
    return index === -1 ? fallback : (argv[index + 1] ?? fallback)
  }
  const env = readEnv()
  const user = env.RABBITMQ_USER ?? 'uml'
  const password = env.RABBITMQ_PASSWORD ?? ''
  return {
    gateway: value('gateway', process.env.E2E_GATEWAY_URL ?? 'http://localhost:8080'),
    rabbit: value('rabbit', `amqp://${encodeURIComponent(user)}:${encodeURIComponent(password)}@localhost:5672`),
    label: value('label', 'model'),
    config: value('config', 'unspecified'),
    samples: positive(value('samples', '11')),
    edit: !argv.includes('--no-edit'),
  }
}

/** Requirement texts of the samples, in id order: test seeds and few-shot alike — at inference both are just input. */
function requirementTexts(limit: number): { id: string; requirements: string }[] {
  return readdirSync(SAMPLES)
    .filter((name) => /^sample_\d+\.json$/.test(name))
    .sort()
    .slice(0, limit)
    .map((name) => {
      const sample = JSON.parse(readFileSync(join(SAMPLES, name), 'utf8')) as { id: string; requirements: string }
      return { id: sample.id, requirements: sample.requirements }
    })
}

async function call<T>(options: Options, token: string | null, method: string, path: string, body?: unknown) {
  const response = await fetch(`${options.gateway}${path}`, {
    method,
    headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!response.ok) throw new Error(`${method} ${path} → ${response.status} ${await response.text()}`)
  return (await response.json()) as T
}

async function logIn(options: Options, email: string): Promise<string> {
  const { accessToken } = await call<{ accessToken: string }>(options, null, 'POST', '/api/auth/login', {
    email,
    password: PASSWORD,
  })
  return accessToken
}

async function signIn(options: Options): Promise<{ email: string; token: string; userId: string }> {
  const email = `ai-latency-${randomUUID()}@uml.local`
  const { id } = await call<{ id: string }>(options, null, 'POST', '/api/auth/register', {
    email,
    password: PASSWORD,
    displayName: 'AI latency',
  })
  return { email, token: await logIn(options, email), userId: id }
}

/** Waits for the end of a job on its progress stream; the figures come from the events, not from here. */
async function runJob(options: Options, token: string, body: object): Promise<{ jobId: string; end: string }> {
  const { jobId } = await call<{ jobId: string }>(options, token, 'POST', '/api/ai/jobs', body)
  await sleep(PAUSE_MS)
  const response = await fetch(`${options.gateway}/api/ai/jobs/${jobId}/events`, {
    headers: { Authorization: `Bearer ${token}`, Accept: 'text/event-stream' },
  })
  const text = await response.text()
  const end = [...text.matchAll(/^event: (\S+)/gm)].map((m) => m[1]).pop() ?? 'unknown'
  await sleep(PAUSE_MS)
  return { jobId, end }
}

const percentile = (values: number[], p: number): number | null => {
  if (values.length === 0) return null
  const sorted = [...values].sort((a, b) => a - b)
  const rank = (p / 100) * (sorted.length - 1)
  const low = Math.floor(rank)
  const high = Math.ceil(rank)
  return Math.round(sorted[low]! + (sorted[high]! - sorted[low]!) * (rank - low))
}

const csv = (rows: (string | number | boolean | null)[][]) =>
  rows.map((row) => row.map((cell) => (cell === null ? '' : String(cell).replace(/,/g, ';'))).join(',')).join('\n') +
  '\n'

async function main(): Promise<void> {
  const options = parseOptions(process.argv.slice(2))
  const connection = await amqp.connect(options.rabbit)
  const channel = await connection.createChannel()
  await channel.assertExchange('uml.events', 'topic', { durable: true })
  const { queue } = await channel.assertQueue('', { exclusive: true, autoDelete: true })
  await channel.bindQueue(queue, 'uml.events', 'usage.recorded')
  await channel.bindQueue(queue, 'uml.events', 'ai.job.#')
  const usage: Usage[] = []
  const jobs: JobEnd[] = []
  const account = await signIn(options)
  const { userId } = account
  await channel.consume(
    queue,
    (message) => {
      if (!message) return
      const event = JSON.parse(message.content.toString('utf8')) as { type: string; payload: Record<string, unknown> }
      if (event.payload.userId === userId) {
        if (event.type === 'usage.recorded') usage.push(event.payload as unknown as Usage)
        else if (event.type === 'ai.job.succeeded' || event.type === 'ai.job.failed') {
          jobs.push(event.payload as unknown as JobEnd)
        }
      }
      channel.ack(message)
    },
    { noAck: false },
  )

  const started = new Date()
  for (const sample of requirementTexts(options.samples)) {
    // Access tokens live 15 minutes and a run with a real model is longer: sign in again for every sample.
    const token = await logIn(options, account.email)
    const project = await call<{ id: string }>(options, token, 'POST', '/api/projects', {
      name: `latency ${sample.id}`,
    })
    const generated = await runJob(options, token, {
      projectId: project.id,
      task: 'generate',
      prompt: sample.requirements,
      language: 'en',
    })
    console.log(`${sample.id} generate → ${generated.end}`)
    if (generated.end !== 'done') {
      const failed = await call<{ error?: { code?: string; message?: string } }>(
        options,
        token,
        'GET',
        `/api/ai/jobs/${generated.jobId}`,
      )
      console.log(`  ${failed.error?.code ?? 'unknown'}: ${failed.error?.message ?? ''}`)
    }
    if (options.edit && generated.end === 'done') {
      const job = await call<{ changeSet: { diagram: string; diagramId: string }[] }>(
        options,
        token,
        'GET',
        `/api/ai/jobs/${generated.jobId}`,
      )
      const diagramId = job.changeSet.find((c) => c.diagram === 'usecase')?.diagramId
      if (diagramId) {
        const edited = await runJob(options, token, {
          projectId: project.id,
          task: 'edit',
          diagramId,
          prompt: 'Add an Administrator actor who manages the accounts of the other users.',
          language: 'en',
        })
        console.log(`${sample.id} edit → ${edited.end}`)
      }
    }
  }
  // The last events may still be on their way.
  await sleep(3000)
  await channel.close()
  await connection.close()

  await mkdir(MEASUREMENTS, { recursive: true })
  const day = started.toISOString().slice(0, 10)
  const base = join(MEASUREMENTS, `${day}-ai-latency-${options.label}`)
  await writeFile(
    `${base}-calls.csv`,
    csv([
      [
        'jobId',
        'step',
        'attempt',
        'outcome',
        'status',
        'model',
        'fallback',
        'cacheHit',
        'tokensIn',
        'tokensOut',
        'latencyMs',
      ],
      ...usage.map((u) => [
        u.jobId,
        u.step,
        u.attempt,
        u.outcome,
        u.status,
        u.model,
        u.fallback,
        u.cacheHit,
        u.tokensIn,
        u.tokensOut,
        u.latencyMs,
      ]),
    ]),
  )
  await writeFile(
    `${base}-jobs.csv`,
    csv([
      ['jobId', 'task', 'status', 'durationMs', 'tokensIn', 'tokensOut', 'repairRounds', 'errorCode'],
      ...jobs.map((j) => [
        j.jobId,
        j.task,
        j.status,
        j.durationMs,
        j.totalTokensIn,
        j.totalTokensOut,
        j.repairRounds,
        j.errorCode,
      ]),
    ]),
  )

  const summaryFile = join(MEASUREMENTS, `${day}-ai-latency-summary.csv`)
  const header = [
    'label',
    'config',
    'task',
    'jobs',
    'succeeded',
    'jobP50Ms',
    'jobP95Ms',
    'callP50Ms',
    'callP95Ms',
    'tokensOutPerSecond',
    'repairRate',
    'fallbackCalls',
    'cacheHits',
  ]
  const rows: (string | number | null)[][] = []
  for (const task of ['generate', 'edit']) {
    const ofTask = jobs.filter((j) => j.task === task)
    const ids = new Set(ofTask.map((j) => j.jobId))
    const calls = usage.filter((u) => ids.has(u.jobId))
    const timed = calls.filter((u) => !u.cacheHit && u.status === 'ok')
    const durations = ofTask.filter((j) => j.status === 'succeeded' && j.durationMs !== null).map((j) => j.durationMs!)
    const seconds = timed.reduce((sum, u) => sum + u.latencyMs, 0) / 1000
    rows.push([
      options.label,
      options.config,
      task,
      ofTask.length,
      ofTask.filter((j) => j.status === 'succeeded').length,
      percentile(durations, 50),
      percentile(durations, 95),
      percentile(
        timed.map((u) => u.latencyMs),
        50,
      ),
      percentile(
        timed.map((u) => u.latencyMs),
        95,
      ),
      seconds > 0 ? Math.round((timed.reduce((sum, u) => sum + u.tokensOut, 0) / seconds) * 10) / 10 : null,
      ofTask.length > 0
        ? Math.round((ofTask.filter((j) => j.repairRounds > 0).length / ofTask.length) * 100) / 100
        : null,
      calls.filter((u) => u.fallback).length,
      calls.filter((u) => u.cacheHit).length,
    ])
  }
  if (!existsSync(summaryFile)) await writeFile(summaryFile, csv([header]))
  await appendFile(summaryFile, csv(rows))
  console.table(rows.map((row) => Object.fromEntries(header.map((name, i) => [name, row[i]]))))
  console.log(`Wrote ${base}-calls.csv, ${base}-jobs.csv and a row per task in ${summaryFile}`)
}

main().catch((error: unknown) => {
  console.error(error)
  process.exit(1)
})

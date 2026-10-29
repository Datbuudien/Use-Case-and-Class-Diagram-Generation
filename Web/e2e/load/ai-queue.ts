/**
 * What happens when several people ask the AI at once (PLAN §9.3): of the time a generate takes, how much is spent
 * waiting for a worker and how much is the model answering.
 *
 * N accounts (default 5), each with its own project, send one generate at the same moment through the gateway. Every
 * figure comes from the AI service, not from this script's clock:
 *   - queue  = startedAt − createdAt of the job (service clock): waiting for a free worker;
 *   - model  = sum of `latencyMs` of the job's `usage.recorded` events: LiteLLM → Ollama, every attempt;
 *   - other  = finishedAt − startedAt − model: prompt, parsing, schema and lint checks, snapshot and apply;
 *   - total  = finishedAt − createdAt, which is also the `durationMs` of `ai.job.succeeded` / `ai.job.failed`.
 * The end of each job is taken from those events on the `uml.events` exchange, so a job that waits many minutes in
 * the queue never holds an HTTP stream open; the job and its steps are then read once from the API.
 *
 * The platform must be running with the model behind LiteLLM (`npm run stack:up`, `npm run model:url -- <URL>`), and
 * LiteLLM's cache purged if these requirement texts were sent before. RabbitMQ is reached on localhost:5672 with the
 * credentials of infra/.env. The worker count is the AI service's AI_WORKER_CONCURRENCY; the script cannot see it,
 * `--workers` only labels the run, and the summary also reports how many jobs were seen running at the same time.
 *
 *   npx tsx load/ai-queue.ts --label uml-qwen3-8b-v1.1 --config kaggle-t4-tunnel --workers 1
 *   npx tsx load/ai-queue.ts --label mock --config e2e-mock --suffix " [mock:slow]"
 *
 * Writes Web/docs/measurements/<day>-ai-queue-<label>-n<N>-jobs.csv (one row per job), -calls.csv (one row per model
 * call) and appends one row to <day>-ai-queue-summary.csv.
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
/** Sign-up and project creation happen one account after another, below the gateway's per-IP limits. */
const SETUP_PAUSE_MS = 500

type Options = {
  gateway: string
  rabbit: string
  label: string
  config: string
  workers: string
  concurrent: number
  offset: number
  suffix: string
  timeoutMinutes: number
}

type Usage = {
  userId: string
  jobId: string
  step: string
  attempt: number
  model: string
  tokensIn: number
  tokensOut: number
  latencyMs: number
  status: string
  outcome: string | null
  cacheHit: boolean
  fallback: boolean
}
type JobEnd = {
  jobId: string
  status: string
  durationMs: number | null
  repairRounds: number
  errorCode: string | null
}
type Job = {
  id: string
  status: string
  createdAt: string
  startedAt: string | null
  finishedAt: string | null
  steps: { step: string; attempt: number; latencyMs: number; tokensIn: number; tokensOut: number }[]
}
type Slot = { slot: number; sample: string; email: string; userId: string; projectId: string; jobId?: string }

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

function whole(name: string, text: string, min: number): number {
  const number = Number(text)
  if (!Number.isInteger(number) || number < min) throw new Error(`--${name} needs a whole number ≥ ${min}, not ${text}`)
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
    workers: value('workers', 'unspecified'),
    concurrent: whole('concurrent', value('concurrent', '5'), 1),
    offset: whole('offset', value('offset', '0'), 0),
    suffix: value('suffix', ''),
    timeoutMinutes: whole('timeout-minutes', value('timeout-minutes', '60'), 1),
  }
}

/** One different requirement text per request, so LiteLLM's cache cannot answer one from another. */
function requirementTexts(offset: number, count: number): { id: string; requirements: string }[] {
  const texts = readdirSync(SAMPLES)
    .filter((name) => /^sample_\d+\.json$/.test(name))
    .sort()
    .slice(offset, offset + count)
    .map((name) => {
      const sample = JSON.parse(readFileSync(join(SAMPLES, name), 'utf8')) as { id: string; requirements: string }
      return { id: sample.id, requirements: sample.requirements }
    })
  if (texts.length < count) throw new Error(`only ${texts.length} samples from offset ${offset}, ${count} needed`)
  return texts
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

const percentile = (values: number[], p: number): number | null => {
  if (values.length === 0) return null
  const sorted = [...values].sort((a, b) => a - b)
  const rank = (p / 100) * (sorted.length - 1)
  const low = Math.floor(rank)
  const high = Math.ceil(rank)
  return Math.round(sorted[low]! + (sorted[high]! - sorted[low]!) * (rank - low))
}

/** Most jobs seen running at one instant: what the worker count allowed, measured rather than assumed. */
function mostAtOnce(intervals: [number, number][]): number {
  const edges = intervals.flatMap(([start, end]) => [
    [start, 1],
    [end, -1],
  ])
  // An end and a start at the same millisecond are not overlap.
  edges.sort((a, b) => a[0]! - b[0]! || a[1]! - b[1]!)
  let now = 0
  let most = 0
  for (const [, step] of edges) {
    now += step!
    most = Math.max(most, now)
  }
  return most
}

const csv = (rows: (string | number | boolean | null)[][]) =>
  rows.map((row) => row.map((cell) => (cell === null ? '' : String(cell).replace(/,/g, ';'))).join(',')).join('\n') +
  '\n'

async function main(): Promise<void> {
  const options = parseOptions(process.argv.slice(2))
  const texts = requirementTexts(options.offset, options.concurrent)
  const connection = await amqp.connect(options.rabbit)
  const channel = await connection.createChannel()
  await channel.assertExchange('uml.events', 'topic', { durable: true })
  const { queue } = await channel.assertQueue('', { exclusive: true, autoDelete: true })
  await channel.bindQueue(queue, 'uml.events', 'usage.recorded')
  await channel.bindQueue(queue, 'uml.events', 'ai.job.#')

  const runId = randomUUID().slice(0, 8)
  const slots: Slot[] = []
  for (const [slot, text] of texts.entries()) {
    const email = `ai-queue-${runId}-${slot}@uml.local`
    const { id } = await call<{ id: string }>(options, null, 'POST', '/api/auth/register', {
      email,
      password: PASSWORD,
      displayName: `AI queue ${slot}`,
    })
    const token = await logIn(options, email)
    const project = await call<{ id: string }>(options, token, 'POST', '/api/projects', {
      name: `queue ${runId} ${text.id}`,
    })
    slots.push({ slot, sample: text.id, email, userId: id, projectId: project.id })
    await sleep(SETUP_PAUSE_MS)
  }

  const users = new Set(slots.map((s) => s.userId))
  const usage: Usage[] = []
  const ends = new Map<string, JobEnd>()
  await channel.consume(
    queue,
    (message) => {
      if (!message) return
      const event = JSON.parse(message.content.toString('utf8')) as { type: string; payload: Record<string, unknown> }
      if (users.has(event.payload.userId as string)) {
        if (event.type === 'usage.recorded') usage.push(event.payload as unknown as Usage)
        else if (event.type === 'ai.job.succeeded' || event.type === 'ai.job.failed') {
          const end = event.payload as unknown as JobEnd
          ends.set(end.jobId, end)
        }
      }
      channel.ack(message)
    },
    { noAck: false },
  )

  // Tokens first, so the five requests leave as close together as the event loop allows.
  const tokens = await Promise.all(slots.map((s) => logIn(options, s.email)))
  const started = new Date()
  const submitted = await Promise.all(
    slots.map((s, i) =>
      call<{ jobId: string }>(options, tokens[i]!, 'POST', '/api/ai/jobs', {
        projectId: s.projectId,
        task: 'generate',
        prompt: texts[i]!.requirements + options.suffix,
        language: 'en',
      }),
    ),
  )
  submitted.forEach(({ jobId }, i) => (slots[i]!.jobId = jobId))
  console.log(`${slots.length} generate jobs submitted at ${started.toISOString()}`)

  const deadline = Date.now() + options.timeoutMinutes * 60_000
  let reported = 0
  while (slots.some((s) => !ends.has(s.jobId!))) {
    if (Date.now() > deadline) throw new Error(`jobs still running after ${options.timeoutMinutes} min`)
    if (ends.size !== reported) {
      reported = ends.size
      console.log(`  ${reported}/${slots.length} finished (${Math.round((Date.now() - started.getTime()) / 1000)} s)`)
    }
    await sleep(1000)
  }
  // The last usage events are published before the job's end, but give the broker a moment anyway.
  await sleep(2000)
  await channel.close()
  await connection.close()

  type Row = {
    slot: Slot
    job: Job
    end: JobEnd
    queueMs: number
    runMs: number
    modelMs: number
    calls: number
    cacheHits: number
    totalMs: number
  }
  const rows: Row[] = []
  for (const slot of slots) {
    // Access tokens live 15 minutes, shorter than a long queue.
    const token = await logIn(options, slot.email)
    const job = await call<Job>(options, token, 'GET', `/api/ai/jobs/${slot.jobId}`)
    const created = Date.parse(job.createdAt)
    const begun = Date.parse(job.startedAt!)
    const finished = Date.parse(job.finishedAt!)
    const calls = usage.filter((u) => u.jobId === slot.jobId)
    rows.push({
      slot,
      job,
      end: ends.get(slot.jobId!)!,
      queueMs: begun - created,
      runMs: finished - begun,
      modelMs: calls.reduce((sum, u) => sum + u.latencyMs, 0),
      calls: calls.length,
      cacheHits: calls.filter((u) => u.cacheHit).length,
      totalMs: finished - created,
    })
  }
  rows.sort((a, b) => Date.parse(a.job.startedAt!) - Date.parse(b.job.startedAt!))
  const firstCreated = Math.min(...rows.map((r) => Date.parse(r.job.createdAt)))
  const lastFinished = Math.max(...rows.map((r) => Date.parse(r.job.finishedAt!)))

  await mkdir(MEASUREMENTS, { recursive: true })
  const day = started.toISOString().slice(0, 10)
  const base = join(MEASUREMENTS, `${day}-ai-queue-${options.label}-n${slots.length}`)
  await writeFile(
    `${base}-jobs.csv`,
    csv([
      [
        'startOrder',
        'slot',
        'sample',
        'jobId',
        'status',
        'errorCode',
        'createdAt',
        'startedAt',
        'finishedAt',
        'queueMs',
        'modelMs',
        'otherMs',
        'totalMs',
        'eventDurationMs',
        'modelCalls',
        'repairRounds',
        'cacheHits',
        'tokensIn',
        'tokensOut',
      ],
      ...rows.map((r, order) => [
        order + 1,
        r.slot.slot,
        r.slot.sample,
        r.job.id,
        r.job.status,
        r.end.errorCode,
        r.job.createdAt,
        r.job.startedAt,
        r.job.finishedAt,
        r.queueMs,
        r.modelMs,
        r.runMs - r.modelMs,
        r.totalMs,
        r.end.durationMs,
        r.calls,
        r.end.repairRounds,
        r.cacheHits,
        r.job.steps.reduce((sum, s) => sum + s.tokensIn, 0),
        r.job.steps.reduce((sum, s) => sum + s.tokensOut, 0),
      ]),
    ]),
  )
  const order = new Map(rows.map((r, i) => [r.job.id, i + 1]))
  await writeFile(
    `${base}-calls.csv`,
    csv([
      [
        'startOrder',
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
      ...usage
        .filter((u) => order.has(u.jobId))
        .sort((a, b) => order.get(a.jobId)! - order.get(b.jobId)!)
        .map((u) => [
          order.get(u.jobId)!,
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

  const summaryFile = join(MEASUREMENTS, `${day}-ai-queue-summary.csv`)
  const header = [
    'startedAt',
    'label',
    'config',
    'workers',
    'concurrent',
    'mostRunningAtOnce',
    'succeeded',
    'queueP50Ms',
    'queueMaxMs',
    'modelP50Ms',
    'modelMaxMs',
    'otherP50Ms',
    'totalP50Ms',
    'totalMaxMs',
    'queueShare',
    'makespanMs',
    'modelBusyShare',
    'cacheHits',
    'fallbackCalls',
  ]
  const queueMs = rows.map((r) => r.queueMs)
  const modelMs = rows.map((r) => r.modelMs)
  const totalMs = rows.map((r) => r.totalMs)
  const sum = (values: number[]) => values.reduce((a, b) => a + b, 0)
  const makespan = lastFinished - firstCreated
  const summary = [
    started.toISOString(),
    options.label,
    options.config,
    options.workers,
    slots.length,
    mostAtOnce(rows.map((r) => [Date.parse(r.job.startedAt!), Date.parse(r.job.finishedAt!)])),
    rows.filter((r) => r.job.status === 'succeeded').length,
    percentile(queueMs, 50),
    Math.max(...queueMs),
    percentile(modelMs, 50),
    Math.max(...modelMs),
    percentile(
      rows.map((r) => r.runMs - r.modelMs),
      50,
    ),
    percentile(totalMs, 50),
    Math.max(...totalMs),
    // Of all the time users waited, the part spent in the queue.
    Math.round((sum(queueMs) / sum(totalMs)) * 100) / 100,
    makespan,
    // How much of the run the model was answering someone (above 1 when calls overlapped).
    Math.round((sum(modelMs) / makespan) * 100) / 100,
    rows.reduce((n, r) => n + r.cacheHits, 0),
    usage.filter((u) => order.has(u.jobId) && u.fallback).length,
  ]
  if (!existsSync(summaryFile)) await writeFile(summaryFile, csv([header]))
  await appendFile(summaryFile, csv([summary]))
  console.table(
    rows.map((r, i) => ({
      order: i + 1,
      sample: r.slot.sample,
      status: r.job.status,
      queueS: r.queueMs / 1000,
      modelS: r.modelMs / 1000,
      otherS: (r.runMs - r.modelMs) / 1000,
      totalS: r.totalMs / 1000,
      calls: r.calls,
    })),
  )
  console.table([Object.fromEntries(header.map((name, i) => [name, summary[i]]))])
  console.log(`Wrote ${base}-jobs.csv, ${base}-calls.csv and a row in ${summaryFile}`)
  const cached = rows.reduce((n, r) => n + r.cacheHits, 0)
  if (cached > 0) {
    console.warn(`WARNING: ${cached} model calls were answered from LiteLLM's cache — purge it and run again.`)
    process.exitCode = 2
  }
}

main().catch((error: unknown) => {
  console.error(error)
  process.exit(1)
})

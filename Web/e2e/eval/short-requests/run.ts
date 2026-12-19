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
 * wall time is this script's clock around the clarify and draft calls. The writer is whatever the AI service serves —
 * since W15.1 writer-1.1 with its self-check (step `draft_check`, counted among the writer calls; the draft's wall time
 * includes it) — and the writer CSV records the prompt version and the check's outcome of every draft. The AI service's
 * default writer is the fine-tuned one since W15.4, so the run recreates the AI service with writer-1.1 and its
 * self-check (the protocol's writer) before the first arm, checks every draft's prompt version, and restores the
 * defaults at the end.
 *
 *   npm run model:url -- https://<tunnel>.trycloudflare.com     # both models, see the README
 *   npx tsx eval/short-requests/run.ts --label uml-qwen3-8b-v1.1 --config kaggle-t4x2-tunnel
 *
 * Rows are appended as each run ends, so a broken run resumes where it stopped: run the same command with the same
 * --label and --day. Writes Web/docs/measurements/<day>-short-requests-<label>-{jobs,writer,calls}.csv and the
 * PlantUML of every generated diagram in …-diagrams/. Exit code 2 when any model call came from LiteLLM's cache.
 */
import { randomUUID } from 'node:crypto'
import { existsSync, readFileSync } from 'node:fs'
import { appendFile, mkdir, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import {
  answerQuestions,
  ARMS,
  diagramMetrics,
  elementCounts,
  loadRequests,
  MEASUREMENTS,
  PROTOCOL_DIR,
  readTable,
  toCsv,
  wordCount,
  type Answer,
  type Arm,
  type Cell,
  type Question,
  type ShortRequest,
} from './lib'
import {
  defaultRabbitUrl,
  Events,
  HttpError,
  INFRA_JOB_ERRORS,
  INFRA_WRITER_ERRORS,
  PASSWORD,
  Platform,
  sleep,
  WRITER_STEPS,
  type Job,
  type PlatformOptions,
  type Usage,
} from './platform'

type Options = PlatformOptions & {
  rabbit: string
  label: string
  config: string
  day: string
  arms: Arm[]
  only: Set<string> | null
  purge: boolean
  jobTimeoutMinutes: number
}

function parseOptions(argv: string[]): Options {
  const value = (name: string, fallback: string): string => {
    const index = argv.indexOf(`--${name}`)
    return index === -1 ? fallback : (argv[index + 1] ?? fallback)
  }
  const arms = value('arms', ARMS.join(',')).split(',') as Arm[]
  for (const arm of arms) if (!ARMS.includes(arm)) throw new Error(`unknown arm ${arm}; arms are ${ARMS.join(', ')}`)
  const only = value('requests', '')
  return {
    gateway: value('gateway', process.env.E2E_GATEWAY_URL ?? 'http://localhost:8080'),
    rabbit: value('rabbit', defaultRabbitUrl()),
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

type RunOutcome = { jobRow: Cell[]; writerRow: Cell[] | null; calls: Usage[]; infraFailure: string | null }

/** The writer protocol §2 names (writer-1.1 with its self-check), set explicitly since it is no longer the default. */
const PROTOCOL_WRITER = { AI_WRITER_PROMPT: 'writer-1.1', AI_WRITER_CHECK: 'true' }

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
  // From writer-1.1 (W15.1): the prompt the service ran and what its self-check did (`changed`, `unchanged`,
  // `kept-first:<reason>`; empty when no check ran). draftTokensIn/Out include the check's tokens.
  'draftPromptVersion',
  'draftCheck',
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
      if (draft.done.promptVersion !== PROTOCOL_WRITER.AI_WRITER_PROMPT) {
        throw new Error(`the AI service wrote with ${draft.done.promptVersion}, not writer-1.1: was it recreated?`)
      }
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
      draft.ok ? (draft.done.promptVersion ?? null) : null,
      draft.ok && draft.done.check
        ? [draft.done.check.outcome, draft.done.check.reason].filter(Boolean).join(':')
        : null,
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
  const writerCalls = calls.filter((u) => WRITER_STEPS.has(u.step))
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
  console.log("Recreating the AI service with the protocol's writer (writer-1.1 with its self-check)")
  platform.recreateAi(PROTOCOL_WRITER)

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
    console.log('Recreating the AI service with its defaults')
    platform.recreateAi(null)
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

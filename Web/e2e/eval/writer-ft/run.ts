/**
 * The W15.4 writer comparison (protocol: Web/docs/measurements/2026-12-03-writer-ft-protocol.md): direct vs the prompt
 * writer (writer-1.1 on uml-writer, with its self-check) vs the fine-tuned writer (writer-ft-1.0 on uml-writer-ft), over
 * the 44 frozen short requests of inputs.json (one per use case source of the uml-v1.1.0 test split).
 *
 * Arms, one after the other; before each, the AI service is recreated with the arm's settings (a temporary compose
 * override; `direct` with the compose defaults) and LiteLLM's cache is purged. Per input, in a new project: unless
 * `direct`, POST /api/ai/requirements/draft without answers (no clarify: answers would carry the gold text) and the draft,
 * unchanged, is the prompt; a writer that gives no usable draft leaves the short request (`short-fallback`). Then one
 * generate job (both diagrams, the fine-tuned model, no review). A run that fails for the infrastructure is repeated
 * once after 30 s. At the end the AI service is recreated with its defaults.
 *
 * Every figure comes from the platform: the job and its steps (GET /api/ai/jobs/{id}), the `usage.recorded` events,
 * the job's change set, and the job's final IR (`ai.jobs.final_ir`, read with psql in the postgres container), which
 * `py -m uml_eval.writer_ft_eval score` compares with the gold IR afterwards. Every draft must report the arm's prompt
 * version and every writer call the arm's alias, or the run stops (a service not recreated, a key without the alias).
 *
 *   npm run model:url -- https://<tunnel>.trycloudflare.com     # the three models, see the README
 *   npm run eval:writer-ft -w e2e -- --label uml-qwen3-8b-v1.1 --config kaggle-t4x2-tunnel
 *
 * Writes the numbers to Web/docs/measurements/<day>-writer-ft-<label>-{jobs,calls}.csv (WRITER_FT_OUT elsewhere) and the
 * texts — drafts, final IR, PlantUML — to ml/eval/runs/writer-ft/<day>-<label>/ (git-ignored: model outputs on
 * test-split inputs stay off GitHub; WRITER_FT_PRIVATE elsewhere). Rows are appended as each run ends, so the same
 * command with the same --label and --day resumes. Exit code 2 when any model call came from LiteLLM's cache.
 */
import { randomUUID } from 'node:crypto'
import { existsSync, readFileSync } from 'node:fs'
import { appendFile, mkdir, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { diagramMetrics, elementCounts, readTable, toCsv, wordCount, type Cell } from '../short-requests/lib'
import {
  defaultRabbitUrl,
  Events,
  INFRA_JOB_ERRORS,
  INFRA_WRITER_ERRORS,
  PASSWORD,
  Platform,
  sleep,
  WRITER_STEPS,
  type Job,
  type PlatformOptions,
  type Usage,
} from '../short-requests/platform'
import { nearDuplicates } from '../writer-dev/lib'
import {
  ARM_SETUP,
  ARMS,
  CALL_HEADER,
  JOB_HEADER,
  loadInputs,
  PROTOCOL_FILE,
  runFiles,
  useCaseNames,
  UUID,
  type Arm,
  type FinalIr,
  type Input,
} from './lib'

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
  const only = value('inputs', '')
  return {
    gateway: value('gateway', process.env.E2E_GATEWAY_URL ?? 'http://localhost:8080'),
    rabbit: value('rabbit', defaultRabbitUrl()),
    label: value('label', 'model'),
    config: value('config', 'unspecified'),
    day: value('day', new Date().toISOString().slice(0, 10)),
    arms,
    only: only ? new Set(only.split(',')) : null,
    // The e2e stack needs its overlay too, or recreating LiteLLM and the AI service would lose its settings.
    compose: value('compose', 'infra/docker-compose.yml').split(','),
    purge: !argv.includes('--no-purge'),
    quotaLimit: Number(value('quota-limit', '100000000')),
    jobTimeoutMinutes: Number(value('job-timeout-minutes', '20')),
  }
}

/** The alias each arm's writer calls must name (LiteLLM's `requestedModel` of the usage event). */
const WRITER_ALIAS: Record<Arm, Record<string, string>> = {
  direct: {},
  'writer-1.1': { draft: 'uml-writer', draft_check: 'uml-writer' },
  'writer-ft': { draft: 'uml-writer-ft' },
}

type RunOutcome = {
  jobRow: Cell[]
  calls: Usage[]
  draft: Record<string, unknown> | null
  ir: Record<string, unknown> | null
  infraFailure: string | null
}

const sum = (values: number[]) => values.reduce((a, b) => a + b, 0)

/** The job's final IR as the AI service stored it (null for a job that wrote nothing). */
function finalIr(platform: Platform, jobId: string): FinalIr | null {
  if (!UUID.test(jobId)) throw new Error(`unexpected job id ${jobId}`)
  const sql = `SELECT final_ir FROM ai.jobs WHERE id = '${jobId}'`
  const out = platform.docker([
    'exec',
    '-T',
    'postgres',
    'psql',
    '-U',
    'postgres',
    '-d',
    'uml',
    '-v',
    'ON_ERROR_STOP=1',
    '-At',
    '-c',
    sql,
  ])
  const text = out.trim()
  return text ? (JSON.parse(text) as FinalIr) : null
}

async function runOne(
  platform: Platform,
  events: Events,
  options: Options,
  email: string,
  input: Input,
  arm: Arm,
  infraRetries: number,
  inputsSha256: string,
  diagramsDir: string,
): Promise<RunOutcome> {
  const startedAt = new Date().toISOString()
  const token = await platform.logIn(email)
  const project = await platform.call<{ id: string }>(token, 'POST', '/api/projects', {
    name: `writer-ft ${input.id} ${arm}`,
  })
  let prompt = input.text
  let promptSource = 'short'
  let infraFailure: string | null = null
  let writerWallMs = 0
  let draftRecord: Record<string, unknown> | null = null
  let draftOutcome: string | null = null
  let draftPromptVersion: string | null = null
  let draftCheck: string | null = null
  let draftWords: number | null = null

  if (arm !== 'direct') {
    const started = Date.now()
    const draft = await platform.draft(token, { projectId: project.id, prompt: input.text, language: input.language })
    writerWallMs = Date.now() - started
    draftOutcome = draft.ok ? 'ok' : draft.code
    if (draft.ok) {
      draftPromptVersion = draft.done.promptVersion ?? 'writer-1.0'
      if (draftPromptVersion !== ARM_SETUP[arm].promptVersion) {
        throw new Error(
          `the AI service wrote with ${draftPromptVersion}, not ${ARM_SETUP[arm].promptVersion}: recreated?`,
        )
      }
      draftCheck = draft.done.check
        ? [draft.done.check.outcome, draft.done.check.reason].filter(Boolean).join(':')
        : null
      draftWords = draft.done.words
      prompt = draft.done.text
      promptSource = 'draft'
      draftRecord = {
        inputId: input.id,
        arm,
        projectId: project.id,
        promptVersion: draftPromptVersion,
        check: draftCheck,
        resets: draft.resets,
        text: draft.done.text,
      }
    } else {
      promptSource = 'short-fallback'
      if (INFRA_WRITER_ERRORS.has(draft.code) || /^http-5/.test(draft.code)) infraFailure = `draft ${draft.code}`
    }
  }

  const { jobId } = await platform.call<{ jobId: string }>(token, 'POST', '/api/ai/jobs', {
    projectId: project.id,
    task: 'generate',
    prompt,
    language: input.language,
    targets: ['usecase', 'class'],
  })
  await events.waitForEnd(jobId, options.jobTimeoutMinutes)
  await sleep(1500) // the job's last usage event comes before its end event; a moment more for the broker
  // A job can outlive the 15-minute access token taken before it: log in again for what follows.
  const reader = await platform.logIn(email)
  const job = await platform.call<Job>(reader, 'GET', `/api/ai/jobs/${jobId}`)
  const errorCode = job.error?.code ?? null
  if (errorCode && INFRA_JOB_ERRORS.has(errorCode)) infraFailure ??= `job ${errorCode}`
  const succeeded = job.status === 'succeeded'
  const ir = succeeded ? finalIr(platform, jobId) : null

  if (succeeded) {
    for (const diagram of ir ?? []) {
      try {
        const text = await platform.call<string>(reader, 'POST', '/api/ai/export/plantuml', {
          projectId: project.id,
          diagramId: diagram.diagramId,
        })
        await writeFile(join(diagramsDir, `${input.id}-${arm}-${diagram.type}.puml`), text)
      } catch (error) {
        console.warn(`  PlantUML export of ${input.id} ${arm} ${diagram.type} failed: ${String(error)}`)
      }
    }
  }

  const calls = events.usage.filter((u) => u.projectId === project.id)
  const jobCalls = calls.filter((u) => u.jobId === jobId)
  const writerCalls = calls.filter((u) => WRITER_STEPS.has(u.step))
  for (const call of writerCalls) {
    const expected = WRITER_ALIAS[arm][call.step]
    if (expected !== call.requestedModel) {
      throw new Error(`${arm}: a ${call.step} call went to ${call.requestedModel}, not ${expected ?? 'nowhere'}`)
    }
  }
  const usecase = diagramMetrics(job.steps, 'usecase')
  const klass = diagramMetrics(job.steps, 'class')
  const counts = elementCounts(job.changeSet ?? [])
  const jobTotalMs = job.finishedAt && job.createdAt ? Date.parse(job.finishedAt) - Date.parse(job.createdAt) : null
  const jobRow: Cell[] = [
    options.label,
    options.config,
    input.id,
    input.sourceId,
    input.language,
    input.slice,
    arm,
    infraRetries,
    project.id,
    jobId,
    promptSource,
    wordCount(prompt),
    job.status,
    errorCode,
    usecase.schemaValidFirst && klass.schemaValidFirst,
    usecase.lintCleanFirst && klass.lintCleanFirst,
    usecase.repairRounds,
    klass.repairRounds,
    usecase.repairRounds + klass.repairRounds,
    job.warnings?.length ?? 0,
    succeeded ? counts.actors : null,
    succeeded ? counts.useCases : null,
    succeeded ? counts.ucRelations : null,
    succeeded ? counts.classes : null,
    succeeded ? counts.classRelations : null,
    succeeded ? counts.totalElements : null,
    succeeded && ir ? nearDuplicates(useCaseNames(ir)).pairs : null,
    ir !== null,
    jobCalls.length,
    sum(jobCalls.map((u) => u.latencyMs)),
    jobTotalMs,
    writerCalls.length,
    sum(writerCalls.map((u) => u.latencyMs)),
    sum(writerCalls.map((u) => u.tokensIn)),
    sum(writerCalls.map((u) => u.tokensOut)),
    arm === 'direct' ? null : writerWallMs,
    draftOutcome,
    draftPromptVersion,
    draftCheck,
    draftWords,
    jobTotalMs === null ? null : writerWallMs + jobTotalMs,
    calls.filter((u) => u.cacheHit).length,
    calls.filter((u) => u.fallback).length,
    inputsSha256,
    startedAt,
  ]
  const irRecord = { inputId: input.id, arm, jobId, status: job.status, finalIr: ir }
  return { jobRow, calls, draft: draftRecord && { ...draftRecord, jobId }, ir: irRecord, infraFailure }
}

async function append(file: string, header: readonly string[], rows: Cell[][]): Promise<void> {
  if (rows.length === 0) return
  if (!existsSync(file)) await writeFile(file, toCsv([header]))
  await appendFile(file, toCsv(rows))
}

async function appendJsonl(file: string, row: Record<string, unknown> | null): Promise<void> {
  if (row) await appendFile(file, `${JSON.stringify(row)}\n`)
}

async function main(): Promise<void> {
  const options = parseOptions(process.argv.slice(2))
  const { inputs, sha256 } = loadInputs()
  if (!readFileSync(PROTOCOL_FILE, 'utf8').includes(sha256)) {
    throw new Error(`inputs.json (SHA-256 ${sha256}) is not the file the protocol fixed: the protocol comes first`)
  }
  const selected = inputs.filter((i) => options.only === null || options.only.has(i.id))
  const files = runFiles(options.day, options.label)
  await mkdir(files.diagrams, { recursive: true })
  const done = new Set(
    existsSync(files.jobs) ? readTable(readFileSync(files.jobs, 'utf8')).map((r) => `${r.inputId}:${r.arm}`) : [],
  )
  if (done.size > 0) console.log(`Resuming ${files.base}: ${done.size} runs already recorded`)

  const platform = new Platform(options)
  const events = new Events()
  const stop = await events.start(options.rabbit)
  const runId = randomUUID().slice(0, 8)
  const email = `writer-ft-${runId}@uml.local`
  const { id: userId } = await platform.call<{ id: string }>(null, 'POST', '/api/auth/register', {
    email,
    password: PASSWORD,
    displayName: `Writer ft ${runId}`,
  })
  events.userId = userId
  platform.raiseQuota(userId)

  let cacheHits = 0
  let recreated = false
  try {
    for (const arm of options.arms) {
      const todo = selected.filter((i) => !done.has(`${i.id}:${arm}`))
      if (todo.length === 0) continue
      const environment = ARM_SETUP[arm].environment
      console.log(
        `Recreating the AI service for arm ${arm} (${environment ? JSON.stringify(environment) : 'defaults'})`,
      )
      platform.recreateAi(environment)
      recreated = true
      if (options.purge) {
        console.log(`Purging LiteLLM's cache before arm ${arm}`)
        platform.purgeCache()
      }
      for (const input of todo) {
        let outcome: RunOutcome | null = null
        for (let retries = 0; retries <= 1; retries++) {
          const started = Date.now()
          outcome = await runOne(platform, events, options, email, input, arm, retries, sha256, files.diagrams)
          const row = Object.fromEntries(JOB_HEADER.map((h, i) => [h, outcome!.jobRow[i]]))
          console.log(
            `${arm} ${input.id}: ${row.status}${row.errorCode ? ` (${row.errorCode})` : ''}, prompt ${row.promptSource} ${row.promptWords} words, ${row.useCases ?? '-'} use cases, near-duplicate pairs ${row.nearDuplicatePairs ?? '-'}, ${Math.round((Date.now() - started) / 1000)} s`,
          )
          if (!outcome.infraFailure || retries === 1) break
          console.warn(
            `  infrastructure failure (${outcome.infraFailure}); trying ${input.id} ${arm} once more in 30 s`,
          )
          await sleep(30_000)
        }
        const result = outcome!
        cacheHits += result.calls.filter((u) => u.cacheHit).length
        // Texts first: a row in the jobs CSV always has its texts (a crash in between repeats the run on resume).
        await appendJsonl(files.drafts, result.draft)
        await appendJsonl(files.ir, result.ir)
        await append(files.jobs, JOB_HEADER, [result.jobRow])
        await append(
          files.calls,
          CALL_HEADER,
          result.calls.map((u) => [
            options.label,
            input.id,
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
    if (recreated) {
      console.log('Recreating the AI service with its defaults')
      platform.recreateAi(null)
    }
  }
  console.log(`Wrote ${files.jobs}, ${files.calls} and the texts in ${files.texts}`)
  console.log(
    `Next (in ml/eval): py -m uml_eval.writer_ft_eval score --label ${options.label} --day ${options.day}\n` +
      `then (in Web/): npm run eval:writer-ft:summary -w e2e -- --label ${options.label} --day ${options.day}`,
  )
  if (cacheHits > 0) {
    console.warn(`WARNING: ${cacheHits} model calls were answered from LiteLLM's cache — the arms are not independent.`)
    process.exitCode = 2
  }
}

main().catch((error: unknown) => {
  console.error(error)
  process.exit(1)
})

/**
 * The W15.1 writer dev comparison (protocol: Web/docs/measurements/2026-12-02-writer-1.1-dev.md): writer-1.0 against
 * writer-1.1 (with its self-check) on the 10 requests of requests.json.
 *
 * For each writer version, one after the other: the AI service is recreated with AI_WRITER_PROMPT set to it (a
 * temporary compose override, the tracked compose files stay as they are) and LiteLLM's cache is purged. Then, per
 * request, in a new project: POST /api/ai/requirements/draft without answers → the draft, unchanged, is the prompt of
 * a generate job (both diagrams, fine-tuned model, no review) → one CSV row with the draft text, its words, the
 * writer's times, the use case and class names, and the two counts of lib.ts. A run that fails for the
 * infrastructure is repeated once. At the end the AI service is recreated with its defaults.
 *
 *   npm run model:url -- https://<tunnel>.trycloudflare.com     # both models, see the README
 *   npm run eval:writer-dev -w e2e -- --label uml-qwen3-8b-v1.1 --config kaggle-t4x2-tunnel
 *
 * Writes Web/docs/measurements/<day>-writer-dev-<label>.csv and -calls.csv (WRITER_DEV_OUT points a dry run on the
 * mock stack elsewhere); rows are appended as each run ends, so the same command with the same --label and --day
 * resumes. Exit code 2 when any model call came from LiteLLM's cache.
 */
import { randomUUID } from 'node:crypto'
import { existsSync, readFileSync } from 'node:fs'
import { appendFile, mkdir, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { loadRequestSet, PROTOCOL_DIR, readTable, toCsv, type Cell, type DomainRequest } from '../short-requests/lib'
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
import { DEV_REQUESTS_FILE, nearDuplicates, personRules, WRITER_VERSIONS, type WriterVersion } from './lib'

const OUT = process.env.WRITER_DEV_OUT ?? PROTOCOL_DIR

type Options = PlatformOptions & {
  rabbit: string
  label: string
  config: string
  day: string
  versions: WriterVersion[]
  only: Set<string> | null
  purge: boolean
  jobTimeoutMinutes: number
}

function parseOptions(argv: string[]): Options {
  const value = (name: string, fallback: string): string => {
    const index = argv.indexOf(`--${name}`)
    return index === -1 ? fallback : (argv[index + 1] ?? fallback)
  }
  const versions = value('versions', WRITER_VERSIONS.join(',')).split(',') as WriterVersion[]
  for (const version of versions) {
    if (!WRITER_VERSIONS.includes(version)) throw new Error(`unknown writer ${version}: ${WRITER_VERSIONS.join(', ')}`)
  }
  const only = value('requests', '')
  return {
    gateway: value('gateway', process.env.E2E_GATEWAY_URL ?? 'http://localhost:8080'),
    rabbit: value('rabbit', defaultRabbitUrl()),
    label: value('label', 'model'),
    config: value('config', 'unspecified'),
    day: value('day', new Date().toISOString().slice(0, 10)),
    versions,
    only: only ? new Set(only.split(',')) : null,
    // The e2e stack needs its overlay too, or recreating LiteLLM and the AI service would lose its settings.
    compose: value('compose', 'infra/docker-compose.yml').split(','),
    purge: !argv.includes('--no-purge'),
    quotaLimit: Number(value('quota-limit', '100000000')),
    jobTimeoutMinutes: Number(value('job-timeout-minutes', '20')),
  }
}

const HEADER = [
  'label',
  'config',
  'requestId',
  'language',
  'writerVersion',
  'infraRetries',
  'projectId',
  'draftOutcome',
  'draftResets',
  'draftCheck',
  'draftWords',
  'draftWallMs',
  'draftModelMs',
  'checkModelMs',
  'writerTokensIn',
  'writerTokensOut',
  'jobId',
  'jobStatus',
  'jobErrorCode',
  'jobTotalMs',
  'useCaseCount',
  'classCount',
  'nearDuplicatePairs',
  'nearDuplicateGroups',
  'personRules',
  'personRulesWithoutAction',
  'personRulesMissing',
  'useCaseNames',
  'classNames',
  'cacheHits',
  'fallbackCalls',
  'requestsSha256',
  'startedAt',
  'draftText',
]
const CALL_HEADER = [
  'label',
  'requestId',
  'writerVersion',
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

type RunOutcome = { row: Cell[]; calls: Usage[]; infraFailure: string | null }

const sum = (values: number[]) => values.reduce((a, b) => a + b, 0)

async function runOne(
  platform: Platform,
  events: Events,
  options: Options,
  email: string,
  request: DomainRequest,
  version: WriterVersion,
  infraRetries: number,
  requestsSha256: string,
): Promise<RunOutcome> {
  const startedAt = new Date().toISOString()
  const token = await platform.logIn(email)
  const project = await platform.call<{ id: string }>(token, 'POST', '/api/projects', {
    name: `writer-dev ${request.id} ${version}`,
  })
  let infraFailure: string | null = null
  const started = Date.now()
  const draft = await platform.draft(token, { projectId: project.id, prompt: request.text, language: request.language })
  const draftWallMs = Date.now() - started
  if (!draft.ok && (INFRA_WRITER_ERRORS.has(draft.code) || /^http-5/.test(draft.code))) {
    infraFailure = `draft ${draft.code}`
  }
  if (draft.ok && (draft.done.promptVersion ?? 'writer-1.0') !== version) {
    throw new Error(`the AI service wrote with ${draft.done.promptVersion}, not ${version}: was it recreated?`)
  }

  let job: Job | null = null
  if (draft.ok) {
    const { jobId } = await platform.call<{ jobId: string }>(token, 'POST', '/api/ai/jobs', {
      projectId: project.id,
      task: 'generate',
      prompt: draft.done.text,
      language: request.language,
      targets: ['usecase', 'class'],
    })
    await events.waitForEnd(jobId, options.jobTimeoutMinutes)
    await sleep(1500) // the job's last usage event comes before its end event; a moment more for the broker
    job = await platform.call<Job>(await platform.logIn(email), 'GET', `/api/ai/jobs/${jobId}`)
    if (job.error?.code && INFRA_JOB_ERRORS.has(job.error.code)) infraFailure ??= `job ${job.error.code}`
  }

  const added = (job?.changeSet ?? []).filter((c) => c.op === 'added')
  const useCaseNames = added.filter((c) => c.kind === 'usecase').map((c) => c.name ?? '')
  const classNames = added.filter((c) => ['class', 'interface', 'enum'].includes(c.kind)).map((c) => c.name ?? '')
  const text = draft.ok ? draft.done.text : ''
  const duplicates = nearDuplicates(useCaseNames)
  const person = personRules(text)
  const calls = events.usage.filter((u) => u.projectId === project.id)
  const writerCalls = calls.filter((u) => WRITER_STEPS.has(u.step))
  const latency = (step: string) => sum(calls.filter((u) => u.step === step).map((u) => u.latencyMs))
  const succeeded = job?.status === 'succeeded'
  const row: Cell[] = [
    options.label,
    options.config,
    request.id,
    request.language,
    version,
    infraRetries,
    project.id,
    draft.ok ? 'ok' : draft.code,
    draft.resets,
    draft.ok && draft.done.check ? [draft.done.check.outcome, draft.done.check.reason].filter(Boolean).join(':') : null,
    draft.ok ? draft.done.words : null,
    draftWallMs,
    latency('draft'),
    latency('draft_check'),
    sum(writerCalls.map((u) => u.tokensIn)),
    sum(writerCalls.map((u) => u.tokensOut)),
    job?.id ?? null,
    job?.status ?? null,
    job?.error?.code ?? null,
    job?.finishedAt && job.createdAt ? Date.parse(job.finishedAt) - Date.parse(job.createdAt) : null,
    succeeded ? useCaseNames.length : null,
    succeeded ? classNames.length : null,
    succeeded ? duplicates.pairs : null,
    succeeded ? JSON.stringify(duplicates.groups) : null,
    draft.ok ? person.rules : null,
    draft.ok ? person.missing.length : null,
    draft.ok ? JSON.stringify(person.missing) : null,
    JSON.stringify(useCaseNames),
    JSON.stringify(classNames),
    calls.filter((u) => u.cacheHit).length,
    calls.filter((u) => u.fallback).length,
    requestsSha256,
    startedAt,
    text || null,
  ]
  return { row, calls, infraFailure }
}

async function append(file: string, header: string[], rows: Cell[][]): Promise<void> {
  if (rows.length === 0) return
  if (!existsSync(file)) await writeFile(file, toCsv([header]))
  await appendFile(file, toCsv(rows))
}

async function main(): Promise<void> {
  const options = parseOptions(process.argv.slice(2))
  const { requests, sha256, protocol } = loadRequestSet(DEV_REQUESTS_FILE)
  if (!readFileSync(join(PROTOCOL_DIR, protocol), 'utf8').includes(sha256)) {
    throw new Error(`requests.json (SHA-256 ${sha256}) is not the file ${protocol} fixed: the protocol comes first`)
  }
  const selected = requests.filter((r) => options.only === null || options.only.has(r.id))
  await mkdir(OUT, { recursive: true })
  const base = join(OUT, `${options.day}-writer-dev-${options.label}`)
  const files = { runs: `${base}.csv`, calls: `${base}-calls.csv` }
  const done = new Set(
    existsSync(files.runs)
      ? readTable(readFileSync(files.runs, 'utf8')).map((r) => `${r.requestId}:${r.writerVersion}`)
      : [],
  )
  if (done.size > 0) console.log(`Resuming ${base}: ${done.size} runs already recorded`)

  const platform = new Platform(options)
  const events = new Events()
  const stop = await events.start(options.rabbit)
  const runId = randomUUID().slice(0, 8)
  const email = `writer-dev-${runId}@uml.local`
  const { id: userId } = await platform.call<{ id: string }>(null, 'POST', '/api/auth/register', {
    email,
    password: PASSWORD,
    displayName: `Writer dev ${runId}`,
  })
  events.userId = userId
  platform.raiseQuota(userId)

  let cacheHits = 0
  let recreated = false
  try {
    for (const version of options.versions) {
      const todo = selected.filter((r) => !done.has(`${r.id}:${version}`))
      if (todo.length === 0) continue
      console.log(`Recreating the AI service with AI_WRITER_PROMPT=${version}`)
      platform.recreateAi({ AI_WRITER_PROMPT: version, AI_WRITER_CHECK: 'true' })
      recreated = true
      if (options.purge) {
        console.log(`Purging LiteLLM's cache before ${version}`)
        platform.purgeCache()
      }
      for (const request of todo) {
        let outcome: RunOutcome | null = null
        for (let retries = 0; retries <= 1; retries++) {
          const started = Date.now()
          outcome = await runOne(platform, events, options, email, request, version, retries, sha256)
          const row = Object.fromEntries(HEADER.map((h, i) => [h, outcome!.row[i]]))
          console.log(
            `${version} ${request.id}: draft ${row.draftOutcome} ${row.draftWords ?? '-'} words (check ${row.draftCheck ?? '-'}), job ${row.jobStatus ?? '-'}, ${row.useCaseCount ?? '-'} use cases, near-duplicate pairs ${row.nearDuplicatePairs ?? '-'}, person rules without action ${row.personRulesWithoutAction ?? '-'}, ${Math.round((Date.now() - started) / 1000)} s`,
          )
          if (!outcome.infraFailure || retries === 1) break
          console.warn(`  infrastructure failure (${outcome.infraFailure}); trying once more in 30 s`)
          await sleep(30_000)
        }
        const result = outcome!
        cacheHits += result.calls.filter((u) => u.cacheHit).length
        await append(files.runs, HEADER, [result.row])
        await append(
          files.calls,
          CALL_HEADER,
          result.calls.map((u) => [
            options.label,
            request.id,
            version,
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
  console.log(`Wrote ${files.runs} and ${files.calls}`)
  console.log(`Next: npm run eval:writer-dev:summary -w e2e -- --label ${options.label} --day ${options.day}`)
  if (cacheHits > 0) {
    console.warn(`WARNING: ${cacheHits} model calls were answered from LiteLLM's cache.`)
    process.exitCode = 2
  }
}

main().catch((error: unknown) => {
  console.error(error)
  process.exit(1)
})

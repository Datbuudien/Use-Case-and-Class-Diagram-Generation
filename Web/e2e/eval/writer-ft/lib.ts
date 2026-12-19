// Shared, side-effect-free pieces of the W15.4 writer comparison (protocol:
// Web/docs/measurements/2026-12-03-writer-ft-protocol.md): the frozen inputs, the arms and what each one runs, the
// columns of the CSVs and where the outputs go.
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { PROTOCOL_DIR, REPO, sha256, wordCount } from '../short-requests/lib'

export const INPUTS_FILE = join(REPO, 'Web', 'e2e', 'eval', 'writer-ft', 'inputs.json')
export const PROTOCOL_FILE = join(PROTOCOL_DIR, '2026-12-03-writer-ft-protocol.md')
/** Where the numbers go (the protocol's folder; WRITER_FT_OUT points a dry run on the mock stack elsewhere). */
export const OUT = process.env.WRITER_FT_OUT ?? join(REPO, 'Web', 'docs', 'measurements')
/**
 * Where the texts go — drafts, generated IR, PlantUML: model outputs on test-split inputs, which stay off GitHub (owner
 * decision of 2026-10-20, ml/eval/.gitignore). WRITER_FT_PRIVATE points a dry run elsewhere.
 */
export const PRIVATE = process.env.WRITER_FT_PRIVATE ?? join(REPO, 'ml', 'eval', 'runs', 'writer-ft')

/** direct = the short request as it is; writer-1.1 = the prompt writer (with its self-check); writer-ft = fine-tuned. */
export const ARMS = ['direct', 'writer-1.1', 'writer-ft'] as const
export type Arm = (typeof ARMS)[number]

/**
 * The AI service's settings per arm (a temporary compose override; `null` = the compose defaults) and the prompt
 * version every draft of the arm must report in `done.promptVersion` (null: the arm has no writer).
 */
export const ARM_SETUP: Record<Arm, { environment: Record<string, string> | null; promptVersion: string | null }> = {
  direct: { environment: null, promptVersion: null },
  'writer-1.1': {
    environment: { AI_WRITER_PROMPT: 'writer-1.1', AI_WRITER_CHECK: 'true' },
    promptVersion: 'writer-1.1',
  },
  'writer-ft': { environment: { AI_WRITER_PROMPT: 'writer-ft-1.0' }, promptVersion: 'writer-ft-1.0' },
}

/** The paired comparisons that decide (protocol §6), in this order: [first arm, second arm]. */
export const COMPARISONS: readonly [Arm, Arm][] = [
  ['writer-1.1', 'writer-ft'],
  ['direct', 'writer-ft'],
]

export type Input = {
  id: string
  sourceId: string
  language: 'en' | 'vi'
  slice: 'test-seed-golden' | 'seen-domain' | 'unseen-domain'
  text: string
  words: number
  teacherAttempt: number
  goldTextSha256: string
}

export type InputSet = { inputs: Input[]; sha256: string; protocol: string }

export const INPUT_COUNT = 44
export const LANGUAGE_COUNTS = { en: 31, vi: 13 } as const
export const MIN_WORDS = 4
export const MAX_WORDS = 15

/** The frozen inputs, checked against the rules of their procedure (W15.3 filters: 4–15 words). */
export function loadInputs(file = INPUTS_FILE): InputSet {
  const bytes = readFileSync(file)
  const data = JSON.parse(bytes.toString('utf8')) as { protocol: string; requests: Input[] }
  const ids = new Set<string>()
  const sources = new Set<string>()
  for (const input of data.requests) {
    if (ids.has(input.id) || sources.has(input.sourceId)) throw new Error(`duplicate input ${input.id}`)
    ids.add(input.id)
    sources.add(input.sourceId)
    const words = wordCount(input.text)
    if (words !== input.words || words < MIN_WORDS || words > MAX_WORDS) {
      throw new Error(`${input.id} has ${words} words (${input.words} recorded, ${MIN_WORDS}–${MAX_WORDS} allowed)`)
    }
  }
  if (data.requests.length !== INPUT_COUNT) throw new Error(`${data.requests.length} inputs, ${INPUT_COUNT} expected`)
  for (const language of ['en', 'vi'] as const) {
    const count = data.requests.filter((i) => i.language === language).length
    if (count !== LANGUAGE_COUNTS[language])
      throw new Error(`${count} ${language} inputs, ${LANGUAGE_COUNTS[language]}`)
  }
  return { inputs: data.requests, sha256: sha256(bytes), protocol: data.protocol }
}

/** A job id as the AI service writes it: the only value put into the psql command, so it is checked first. */
export const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/

export type FinalIr = { diagramId: string; type: 'usecase' | 'class'; ir: Record<string, unknown> }[]

/** The use case names of a job's final IR (the use case diagram's `useCases`). */
export function useCaseNames(finalIr: FinalIr | null): string[] {
  const diagram = finalIr?.find((d) => d.type === 'usecase')?.ir as { useCases?: { name?: unknown }[] } | undefined
  return (diagram?.useCases ?? []).map((u) => (typeof u.name === 'string' ? u.name : '')).filter(Boolean)
}

export const JOB_HEADER = [
  'label',
  'config',
  'inputId',
  'sourceId',
  'language',
  'slice',
  'arm',
  'infraRetries',
  'projectId',
  'jobId',
  'promptSource',
  'promptWords',
  'status',
  'errorCode',
  'schemaValidFirst',
  'lintCleanNoRepair',
  'ucRepairRounds',
  'classRepairRounds',
  'repairRounds',
  'warnings',
  'actors',
  'useCases',
  'ucRelations',
  'classes',
  'classRelations',
  'totalElements',
  'nearDuplicatePairs',
  'finalIrStored',
  'jobModelCalls',
  'jobModelMs',
  'jobTotalMs',
  'writerCalls',
  'writerModelMs',
  'writerTokensIn',
  'writerTokensOut',
  'writerWallMs',
  'draftOutcome',
  'draftPromptVersion',
  'draftCheck',
  'draftWords',
  'timeToDiagramMs',
  'cacheHits',
  'fallbackCalls',
  'inputsSha256',
  'startedAt',
] as const

export const CALL_HEADER = [
  'label',
  'inputId',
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
] as const

/** File names of one run: numbers under OUT (committed), texts under PRIVATE (git-ignored). */
export function runFiles(day: string, label: string, out = OUT, privateDir = PRIVATE) {
  const base = join(out, `${day}-writer-ft-${label}`)
  const texts = join(privateDir, `${day}-${label}`)
  return {
    base,
    jobs: `${base}-jobs.csv`,
    calls: `${base}-calls.csv`,
    scores: `${base}-scores.csv`,
    summaryCsv: `${base}-summary.csv`,
    summaryMd: `${base}-summary.md`,
    texts,
    drafts: join(texts, 'drafts.jsonl'),
    ir: join(texts, 'ir.jsonl'),
    diagrams: join(texts, 'diagrams'),
  }
}

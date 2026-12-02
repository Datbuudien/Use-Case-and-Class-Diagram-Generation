// Shared, side-effect-free pieces of the short-request experiment (protocol:
// Web/docs/measurements/2026-11-30-short-requests-protocol.md): the requests and their answer sheets, the rule that
// answers the writer's questions, the metrics read from a job, CSV, SSE and the exact sign test.
import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { writeFile } from 'node:fs/promises'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { format, resolveConfig } from 'prettier'

export const HERE = dirname(fileURLToPath(import.meta.url))
export const WEB = join(HERE, '..', '..', '..')
export const REPO = join(WEB, '..')
/** Where the protocol lives. */
export const PROTOCOL_DIR = join(WEB, 'docs', 'measurements')
/** Where runs write; SHORT_REQUESTS_OUT points a dry run on the mock stack elsewhere. */
export const MEASUREMENTS = process.env.SHORT_REQUESTS_OUT ?? PROTOCOL_DIR
export const REQUESTS_FILE = join(HERE, 'requests.json')

/** direct = the short request as it is; writer = arm A (draft, accepted unchanged); clarify-writer = arm A+B. */
export const ARMS = ['direct', 'writer', 'clarify-writer'] as const
export type Arm = (typeof ARMS)[number]

export type Category = 'actors' | 'functions' | 'rules'
export type AnswerSheet = Record<Category, string>

export type ShortRequest = {
  id: string
  language: 'vi' | 'en'
  text: string
  domain: string
  terms: string[]
  answers: AnswerSheet
}

export const MIN_WORDS = 4
export const MAX_WORDS = 20

/** Whitespace-separated words: a Vietnamese syllable is a word, as everywhere in this project. */
export const wordCount = (text: string): number => text.split(/\s+/).filter(Boolean).length

export const sha256 = (bytes: Buffer | string): string => createHash('sha256').update(bytes).digest('hex')

/** A request of any set: W14.4's carry answer sheets, the W15.1 writer dev set's do not. */
export type DomainRequest = Omit<ShortRequest, 'answers'> & { answers?: AnswerSheet }

export type RequestSet<R extends DomainRequest = DomainRequest> = { requests: R[]; sha256: string; protocol: string }

/**
 * A file of requests, checked against the rules it declares — `perLanguage` (default 10) and `answerSheets` (default
 * true; W14.4's file declares neither) — and the shared ones: 4–20 words, unique ids, domain terms.
 */
export function loadRequestSet(file: string): RequestSet {
  const bytes = readFileSync(file)
  const data = JSON.parse(bytes.toString('utf8')) as {
    protocol: string
    perLanguage?: number
    answerSheets?: boolean
    requests: DomainRequest[]
  }
  const perLanguage = data.perLanguage ?? 10
  const answerSheets = data.answerSheets ?? true
  const ids = new Set<string>()
  for (const request of data.requests) {
    if (ids.has(request.id)) throw new Error(`duplicate request id ${request.id}`)
    ids.add(request.id)
    const words = wordCount(request.text)
    if (words < MIN_WORDS || words > MAX_WORDS) throw new Error(`${request.id} has ${words} words`)
    if (answerSheets && !(['actors', 'functions', 'rules'] as const).every((key) => request.answers?.[key]?.trim())) {
      throw new Error(`${request.id} needs an answer for actors, functions and rules`)
    }
    if (request.terms.length === 0) throw new Error(`${request.id} has no domain terms`)
  }
  for (const language of ['en', 'vi'] as const) {
    const count = data.requests.filter((r) => r.language === language).length
    if (count !== perLanguage) throw new Error(`${count} requests in ${language}, ${perLanguage} expected`)
  }
  return { requests: data.requests, sha256: sha256(bytes), protocol: data.protocol }
}

/** The requests of the protocol, checked against its own rules: 10 per language, 4–20 words, unique ids. */
export function loadRequests(file = REQUESTS_FILE): RequestSet<ShortRequest> {
  return loadRequestSet(file) as RequestSet<ShortRequest>
}

// --- answering the writer's questions (arm A+B) ---------------------------------------------------------------------

/** Keywords by category, tried in this order; matched on the lower-cased, NFC-normalised question. */
const CATEGORY_PATTERNS: [Category, RegExp][] = [
  [
    'actors',
    /\b(who|whom|users?|roles?|actors?|people|staff|customers?|members?|participants?)\b|(^|[\s,.;:!?])ai([\s,.;:!?]|$)|người dùng|vai trò|đối tượng|tác nhân|người nào|những ai/u,
  ],
  [
    'rules',
    /\b(rules?|polic(y|ies)|limits?|constraints?|conditions?|restrictions?|enforced?|regulations?|status(es)?)\b|quy định|quy tắc|ràng buộc|điều kiện|giới hạn|chính sách|trạng thái/u,
  ],
  [
    'functions',
    /\b(tasks?|functions?|features?|actions?|process(es)?|workflows?|operations?|activities|do|does)\b|chức năng|tác vụ|công việc|tính năng|quy trình|thao tác|nghiệp vụ|làm gì|hoạt động/u,
  ],
]

export function categoryOf(question: string, used: ReadonlySet<Category> = new Set()): Category | null {
  const text = question.normalize('NFC').toLowerCase()
  for (const [category, pattern] of CATEGORY_PATTERNS) {
    if (!used.has(category) && pattern.test(text)) return category
  }
  return null
}

export type Question = { id: string; text: string; suggestions: string[] }
export type Answer = { questionId: string; question: string; answer: string; source: Category | 'suggestion' }

/**
 * The rule fixed in the protocol: each question, in order, takes the answer of the first category (actors, rules,
 * functions) it matches that no earlier question took; otherwise its first suggestion; with no suggestion it stays
 * blank (not sent).
 */
export function answerQuestions(questions: readonly Question[], sheet: AnswerSheet): Answer[] {
  const used = new Set<Category>()
  const answers: Answer[] = []
  for (const question of questions) {
    const category = categoryOf(question.text, used)
    if (category) {
      used.add(category)
      answers.push({ questionId: question.id, question: question.text, answer: sheet[category], source: category })
    } else if (question.suggestions[0]?.trim()) {
      answers.push({
        questionId: question.id,
        question: question.text,
        answer: question.suggestions[0],
        source: 'suggestion',
      })
    }
  }
  return answers
}

// --- what a job says --------------------------------------------------------------------------------------------------

export type JobStep = {
  seq: number
  step: string
  attempt: number
  outcome: string | null
  errorCode: string | null
  tokensIn: number
  tokensOut: number
  latencyMs: number
  cacheHit?: boolean
  fallback?: boolean | null
  lintErrors: { code?: string }[]
}

export type DiagramMetrics = {
  /** The step ran at all (a job that failed on the use case diagram never reaches the class step). */
  reached: boolean
  calls: number
  /** The first answer was one JSON object that passed the schema (lint errors allowed). */
  schemaValidFirst: boolean
  /** The first answer was accepted as it was (after the deterministic fixes): no repair round, no re-ask. */
  lintCleanFirst: boolean
  /** Highest repair round reached (0 = none). */
  repairRounds: number
  /** Answers refused as not one JSON object. */
  rejected: number
}

const PARSED = new Set(['accepted', 'accepted-with-warnings', 'repair'])

export function diagramMetrics(steps: readonly JobStep[], diagram: 'usecase' | 'class'): DiagramMetrics {
  const rows = steps.filter((s) => s.step === diagram).sort((a, b) => a.seq - b.seq)
  const first = rows[0]
  if (!first)
    return { reached: false, calls: 0, schemaValidFirst: false, lintCleanFirst: false, repairRounds: 0, rejected: 0 }
  return {
    reached: true,
    calls: rows.length,
    schemaValidFirst: PARSED.has(first.outcome ?? '') && !first.lintErrors.some((e) => e.code === 'schema'),
    lintCleanFirst: first.outcome === 'accepted',
    repairRounds: Math.max(...rows.map((r) => r.attempt)),
    rejected: rows.filter((r) => r.outcome === 'rejected').length,
  }
}

export type Change = { op: string; diagram: string; kind: string; diagramId?: string }

export type ElementCounts = {
  actors: number
  useCases: number
  ucRelations: number
  classes: number
  classRelations: number
  constraints: number
  totalElements: number
}

/** A generate into an empty project adds every element, so its change set counts the diagrams. */
export function elementCounts(changeSet: readonly Change[]): ElementCounts {
  const added = changeSet.filter((c) => c.op === 'added')
  const count = (test: (c: Change) => boolean) => added.filter(test).length
  const counts = {
    actors: count((c) => c.kind === 'actor'),
    useCases: count((c) => c.kind === 'usecase'),
    ucRelations: count((c) => c.kind === 'relation' && c.diagram === 'usecase'),
    classes: count((c) => c.kind === 'class' || c.kind === 'interface' || c.kind === 'enum'),
    classRelations: count((c) => c.kind === 'relation' && c.diagram === 'class'),
    constraints: count((c) => c.kind === 'constraint'),
  }
  return {
    ...counts,
    totalElements: counts.actors + counts.useCases + counts.ucRelations + counts.classes + counts.classRelations,
  }
}

// --- CSV (RFC 4180: drafts hold commas, quotes and line breaks) -------------------------------------------------------

export type Cell = string | number | boolean | null | undefined

const quote = (cell: Cell): string => {
  if (cell === null || cell === undefined) return ''
  const text = String(cell)
  return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text
}

export const toCsv = (rows: readonly (readonly Cell[])[]): string =>
  rows.map((row) => row.map(quote).join(',')).join('\n') + '\n'

export function parseCsv(text: string): string[][] {
  const rows: string[][] = []
  let row: string[] = []
  let cell = ''
  let quoted = false
  for (let i = 0; i < text.length; i++) {
    const ch = text[i]!
    if (quoted) {
      if (ch === '"' && text[i + 1] === '"') {
        cell += '"'
        i++
      } else if (ch === '"') quoted = false
      else cell += ch
    } else if (ch === '"') quoted = true
    else if (ch === ',') {
      row.push(cell)
      cell = ''
    } else if (ch === '\n' || ch === '\r') {
      if (ch === '\r' && text[i + 1] === '\n') i++
      row.push(cell)
      rows.push(row)
      row = []
      cell = ''
    } else cell += ch
  }
  if (cell !== '' || row.length > 0) {
    row.push(cell)
    rows.push(row)
  }
  return rows
}

/** Rows as objects keyed by the header row. */
export function readTable(text: string): Record<string, string>[] {
  const [header, ...rows] = parseCsv(text)
  if (!header) return []
  return rows
    .filter((r) => r.length > 1 || r[0] !== '')
    .map((r) => Object.fromEntries(header.map((h, i) => [h, r[i] ?? ''])))
}

// --- server-sent events -------------------------------------------------------------------------------------------------

export type SseEvent = { event: string; data: string }

/** Complete events in `buffer` and the unfinished rest; comment lines (keep-alive pings) are skipped. */
export function parseSse(buffer: string): { events: SseEvent[]; rest: string } {
  const blocks = buffer.replace(/\r\n?/g, '\n').split('\n\n')
  const rest = blocks.pop() ?? ''
  const events: SseEvent[] = []
  for (const block of blocks) {
    let event = 'message'
    const data: string[] = []
    for (const line of block.split('\n')) {
      if (line === '' || line.startsWith(':')) continue
      const colon = line.indexOf(':')
      const field = colon < 0 ? line : line.slice(0, colon)
      const value = colon < 0 ? '' : line.slice(colon + 1).replace(/^ /, '')
      if (field === 'event') event = value
      else if (field === 'data') data.push(value)
    }
    if (data.length > 0) events.push({ event, data: data.join('\n') })
  }
  return { events, rest }
}

// --- statistics ---------------------------------------------------------------------------------------------------------

/** Exact two-sided sign test on the discordant pairs (ties dropped); 1 when there are none. */
export function signTest(wins: number, losses: number): number {
  const n = wins + losses
  if (n === 0) return 1
  const k = Math.min(wins, losses)
  let tail = 0
  let binomial = 1 // C(n, 0)
  for (let i = 0; i <= k; i++) {
    tail += binomial
    binomial = (binomial * (n - i)) / (i + 1)
  }
  return Math.min(1, (2 * tail) / 2 ** n)
}

export const median = (values: readonly number[]): number | null => {
  if (values.length === 0) return null
  const sorted = [...values].sort((a, b) => a - b)
  const middle = Math.floor(sorted.length / 2)
  return sorted.length % 2 === 1 ? sorted[middle]! : (sorted[middle - 1]! + sorted[middle]!) / 2
}

export type Paired = { wins: number; ties: number; losses: number; pairs: number; p: number }

/**
 * Per request, the second arm against the first: a win when it is better (`higher` true: larger is better). Requests
 * missing from either arm are left out.
 */
export function pairedCounts(first: Map<string, number>, second: Map<string, number>, higher: boolean): Paired {
  let wins = 0
  let ties = 0
  let losses = 0
  for (const [id, a] of first) {
    const b = second.get(id)
    if (b === undefined) continue
    if (a === b) ties++
    else if (b > a === higher) wins++
    else losses++
  }
  return { wins, ties, losses, pairs: wins + ties + losses, p: signTest(wins, losses) }
}

/** The protocol's wording for a decision metric. */
export function verdict(paired: Paired, alpha = 0.05): 'helps' | 'hurts' | 'no evidence of a difference' {
  if (paired.p < alpha && paired.wins > paired.losses) return 'helps'
  if (paired.p < alpha && paired.losses > paired.wins) return 'hurts'
  return 'no evidence of a difference'
}

/** Writes a generated Markdown report as the workspace's `format:check` expects it. */
export async function writeMarkdown(file: string, text: string): Promise<void> {
  const options = (await resolveConfig(file)) ?? {}
  await writeFile(file, await format(text, { ...options, filepath: file }))
}

/** Deterministic pseudo-random numbers (mulberry32) for the blinded sheet. */
export function seededRandom(seed: number): () => number {
  let state = seed >>> 0
  return () => {
    state = (state + 0x6d2b79f5) >>> 0
    let t = state
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

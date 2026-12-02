/**
 * Table of the W15.1 writer dev comparison, from `<day>-writer-dev-<label>.csv`, written into the results section of
 * the protocol (between its `results:begin` / `results:end` markers) and printed:
 *
 *   npm run eval:writer-dev:summary -w e2e -- --label uml-qwen3-8b-v1.1 --day <day the run started>
 *
 * `--no-write` only prints (a dry run on the mock stack, WRITER_DEV_OUT pointing at its CSV).
 *
 * Both counts are recomputed here from the names and the draft text with lib.ts — the definitions fixed before the
 * run — and a row whose stored count differs stops the summary. n = 10, heuristic counts: no verdict.
 */
import { readFileSync } from 'node:fs'
import { join, relative } from 'node:path'
import { loadRequestSet, median, PROTOCOL_DIR, readTable, writeMarkdown } from '../short-requests/lib'
import { DEV_REQUESTS_FILE, nearDuplicates, personRules, WRITER_VERSIONS, type WriterVersion } from './lib'

const OUT = process.env.WRITER_DEV_OUT ?? PROTOCOL_DIR
const BEGIN = '<!-- results:begin -->'
const END = '<!-- results:end -->'

type Row = Record<string, string>

const num = (value: string): number | null => (value === '' ? null : Number(value))
const fmt = (value: number | null, digits = 0): string => (value === null ? '–' : value.toFixed(digits))
const seconds = (values: number[]) => fmt(values.length ? median(values)! / 1000 : null, 1)

/** The counts of a row as lib.ts defines them; a stored count that differs is an error. */
function counts(row: Row): { pairs: number | null; rules: number | null; missing: number | null } {
  const ok = row.draftOutcome === 'ok'
  const succeeded = row.jobStatus === 'succeeded'
  const pairs = succeeded ? nearDuplicates(JSON.parse(row.useCaseNames || '[]') as string[]).pairs : null
  const person = ok ? personRules(row.draftText ?? '') : null
  const result = { pairs, rules: person?.rules ?? null, missing: person?.missing.length ?? null }
  const stored = {
    pairs: num(row.nearDuplicatePairs ?? ''),
    rules: num(row.personRules ?? ''),
    missing: num(row.personRulesWithoutAction ?? ''),
  }
  if (JSON.stringify(stored) !== JSON.stringify(result)) {
    throw new Error(
      `${row.requestId} ${row.writerVersion}: stored ${JSON.stringify(stored)} ≠ ${JSON.stringify(result)}`,
    )
  }
  return result
}

function versionColumn(rows: Row[]): string[] {
  const ok = rows.filter((r) => r.draftOutcome === 'ok')
  const succeeded = rows.filter((r) => r.jobStatus === 'succeeded')
  const words = ok.map((r) => Number(r.draftWords))
  const checks = ok.map((r) => r.draftCheck ?? '').filter(Boolean)
  const all = rows.map(counts)
  const pairs = all.map((c) => c.pairs).filter((v): v is number => v !== null)
  const missing = all.map((c) => c.missing).filter((v): v is number => v !== null)
  const rules = all.map((c) => c.rules).filter((v): v is number => v !== null)
  const outcome = (prefix: string) => checks.filter((c) => c.startsWith(prefix)).length
  return [
    `${ok.length} of ${rows.length}`,
    words.length ? `${median(words)} (${Math.min(...words)}–${Math.max(...words)})` : '–',
    seconds(ok.map((r) => Number(r.draftWallMs))),
    checks.length ? seconds(ok.filter((r) => r.draftCheck).map((r) => Number(r.checkModelMs))) : '–',
    checks.length ? `${outcome('changed')} / ${outcome('unchanged')} / ${outcome('kept-first')}` : '–',
    `${succeeded.length} of ${ok.length}`,
    fmt(median(succeeded.map((r) => Number(r.useCaseCount)))),
    fmt(median(succeeded.map((r) => Number(r.classCount)))),
    `${pairs.reduce((a, b) => a + b, 0)} (${pairs.filter((p) => p > 0).length} of ${pairs.length})`,
    `${missing.reduce((a, b) => a + b, 0)} of ${rules.reduce((a, b) => a + b, 0)} (${missing.filter((m) => m > 0).length} of ${missing.length})`,
  ]
}

const METRICS = [
  'Drafts written',
  'Draft words, median (min–max)',
  'Draft wall time, median s (self-check included)',
  'Self-check model time, median s',
  'Self-check: changed / unchanged / kept first draft',
  'Jobs succeeded (of drafts written)',
  'Use cases per diagram, median (succeeded jobs)',
  'Classes per diagram, median (succeeded jobs)',
  '(a) Near-duplicate use case pairs: total (requests with ≥ 1 of succeeded)',
  '(b) Person rules without an action bullet: total of person rules (drafts with ≥ 1)',
]

async function main(): Promise<void> {
  const value = (name: string): string | null => {
    const index = process.argv.indexOf(`--${name}`)
    return index === -1 ? null : (process.argv[index + 1] ?? null)
  }
  const label = value('label') ?? 'model'
  const day = value('day') ?? new Date().toISOString().slice(0, 10)
  const file = join(OUT, `${day}-writer-dev-${label}.csv`)
  const rows = readTable(readFileSync(file, 'utf8'))
  const { requests, protocol } = loadRequestSet(DEV_REQUESTS_FILE)
  const versions = WRITER_VERSIONS.filter((v) => rows.some((r) => r.writerVersion === v))
  const of = (version: WriterVersion) => rows.filter((r) => r.writerVersion === version)
  const columns = versions.map((v) => versionColumn(of(v)))

  const lines = [
    `### ${label}, run of ${day}`,
    '',
    `From \`${relative(PROTOCOL_DIR, file).replace(/\\/g, '/')}\` (${rows.length} rows; the draft texts, names and counts of each request are there). n = 10 requests, one run each; heuristic counts, no verdict.`,
    '',
    `| | ${versions.join(' | ')} |`,
    `|---|${versions.map(() => '---:').join('|')}|`,
    ...METRICS.map((metric, i) => `| ${metric} | ${columns.map((c) => c[i]).join(' | ')} |`),
    '',
    `| Request | Lang | ${versions.map((v) => `Words ${v.slice(7)}`).join(' | ')} | ${versions.map((v) => `(a) ${v.slice(7)}`).join(' | ')} | ${versions.map((v) => `(b) ${v.slice(7)}`).join(' | ')} | Self-check |`,
    `|---|---|${[...versions, ...versions, ...versions].map(() => '---:').join('|')}|---|`,
  ]
  for (const request of requests) {
    const cells = versions.map((v) => of(v).find((r) => r.requestId === request.id))
    const values = cells.map((row) => (row ? counts(row) : null))
    lines.push(
      `| ${request.id} | ${request.language} | ${cells.map((r) => r?.draftWords || '–').join(' | ')} | ${values.map((c) => fmt(c?.pairs ?? null)).join(' | ')} | ${values.map((c) => (c?.rules == null ? '–' : `${c.missing}/${c.rules}`)).join(' | ')} | ${cells.find((r) => r?.draftCheck)?.draftCheck ?? '–'} |`,
    )
  }
  lines.push(
    '',
    '(a) pairs per diagram; (b) person rules without an action bullet / person rules in the draft. Words are whitespace-separated (a Vietnamese syllable is a word).',
  )
  const table = lines.join('\n')
  console.log(table)
  if (process.argv.includes('--no-write')) return // a dry run on the mock stack leaves the protocol alone

  const doc = join(PROTOCOL_DIR, protocol)
  const text = readFileSync(doc, 'utf8')
  const begin = text.indexOf(BEGIN)
  const end = text.indexOf(END)
  if (begin < 0 || end < begin) throw new Error(`${protocol} has no ${BEGIN} … ${END} section`)
  await writeMarkdown(doc, `${text.slice(0, begin + BEGIN.length)}\n\n${table}\n\n${text.slice(end)}`)
  console.log(`Wrote the results section of ${relative(process.cwd(), doc)}`)
}

main().catch((error: unknown) => {
  console.error(error)
  process.exit(1)
})

/**
 * Summary of a short-request run: per arm, and paired per request (direct → writer, writer → clarify-writer, and
 * direct → clarify-writer for reference), with the decision wording fixed in the protocol. Reads only the run's CSV.
 *
 *   npx tsx eval/short-requests/summarize.ts --label uml-qwen3-8b-v1.1 --day 2026-12-01
 *
 * Writes <day>-short-requests-<label>-summary.csv (every number of the tables, one per row) and -summary.md (the tables
 * for the README and the thesis).
 */
import { readFileSync } from 'node:fs'
import { writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import {
  ARMS,
  MEASUREMENTS,
  median,
  pairedCounts,
  readTable,
  toCsv,
  verdict,
  writeMarkdown,
  type Arm,
  type Cell,
  type Paired,
} from './lib'

const value = (argv: string[], name: string, fallback?: string): string => {
  const index = argv.indexOf(`--${name}`)
  const found = index === -1 ? fallback : argv[index + 1]
  if (found === undefined) throw new Error(`--${name} is required`)
  return found
}

const ARM_TITLE: Record<Arm, string> = {
  direct: 'Thẳng',
  writer: 'A (viết đề)',
  'clarify-writer': 'A+B (hỏi lại + viết đề)',
}
const PAIRS: [Arm, Arm, boolean][] = [
  ['direct', 'writer', true],
  ['writer', 'clarify-writer', true],
  ['direct', 'clarify-writer', false],
]

/** Decision metrics (protocol §6): binary, larger is better. */
const DECISION = ['succeeded', 'lintCleanNoRepair', 'schemaValidFirst'] as const
/** Descriptive paired metrics: name, larger is better. */
const DESCRIPTIVE: [string, boolean][] = [
  ['totalElements', true],
  ['repairRounds', false],
  ['timeToDiagramMs', false],
]

type Row = Record<string, string>

const bool = (row: Row, key: string) => (row[key] === 'true' ? 1 : 0)
const num = (row: Row, key: string): number | null =>
  row[key] === '' || row[key] === undefined ? null : Number(row[key])

function metric(row: Row, name: string): number | null {
  if (name === 'succeeded') return row.status === 'succeeded' ? 1 : 0
  if (name === 'lintCleanNoRepair' || name === 'schemaValidFirst') return bool(row, name)
  return num(row, name)
}

function byRequest(rows: Row[], arm: Arm, name: string): Map<string, number> {
  const map = new Map<string, number>()
  for (const row of rows.filter((r) => r.arm === arm)) {
    const v = metric(row, name)
    if (v !== null) map.set(row.requestId ?? '', v)
  }
  return map
}

const fmt = (v: number | null, digits = 1) => (v === null ? '–' : Number.isInteger(v) ? String(v) : v.toFixed(digits))
const seconds = (ms: number | null) => (ms === null ? null : Math.round(ms / 100) / 10)

async function main(): Promise<void> {
  const argv = process.argv.slice(2)
  const label = value(argv, 'label')
  const day = value(argv, 'day')
  const base = join(MEASUREMENTS, `${day}-short-requests-${label}`)
  // The last row of a request and arm counts (a resumed run never writes one twice, but be safe).
  const latest = new Map<string, Row>()
  for (const row of readTable(readFileSync(`${base}-jobs.csv`, 'utf8'))) latest.set(`${row.requestId}:${row.arm}`, row)
  const rows = [...latest.values()]
  const csvRows: Cell[][] = [['section', 'arm', 'pair', 'metric', 'value', 'wins', 'ties', 'losses', 'p', 'verdict']]
  const md: string[] = [
    `# Short requests — ${label} (${day})`,
    '',
    `Source: \`${base.slice(MEASUREMENTS.length + 1)}-jobs.csv\`.`,
    '',
  ]

  // Per arm.
  const armStats = ARMS.map((arm) => {
    const own = rows.filter((r) => r.arm === arm)
    const ok = own.filter((r) => r.status === 'succeeded')
    const med = (key: string, from = ok) => median(from.map((r) => num(r, key)).filter((v): v is number => v !== null))
    return {
      arm,
      n: own.length,
      succeeded: ok.length,
      schemaValidFirst: own.filter((r) => r.schemaValidFirst === 'true').length,
      lintCleanNoRepair: own.filter((r) => r.lintCleanNoRepair === 'true').length,
      withRepair: own.filter((r) => Number(r.repairRounds) > 0).length,
      withWarnings: ok.filter((r) => Number(r.warnings) > 0).length,
      writerFallbacks: own.filter((r) => r.promptSource === 'short-fallback').length,
      infraRetries: own.filter((r) => Number(r.infraRetries) > 0).length,
      promptWords: med('promptWords', own),
      questions: med('questions', own),
      actors: med('actors'),
      useCases: med('useCases'),
      classes: med('classes'),
      ucRelations: med('ucRelations'),
      classRelations: med('classRelations'),
      totalElements: med('totalElements'),
      writerWallMs: med('writerWallMs', own),
      jobTotalMs: med('jobTotalMs', own),
      timeToDiagramMs: med('timeToDiagramMs', own),
      cacheHits: own.reduce((n, r) => n + Number(r.cacheHits || 0), 0),
      fallbackCalls: own.reduce((n, r) => n + Number(r.fallbackCalls || 0), 0),
    }
  })
  for (const stats of armStats) {
    for (const [key, v] of Object.entries(stats)) {
      if (key !== 'arm') csvRows.push(['arm', stats.arm, '', key, v as number | null, null, null, null, null, null])
    }
  }
  md.push(
    '## Theo nhánh',
    '',
    `| Chỉ số | ${ARMS.map((a) => ARM_TITLE[a]).join(' | ')} |`,
    `|---|${ARMS.map(() => '---:').join('|')}|`,
  )
  const line = (title: string, pick: (s: (typeof armStats)[number]) => string) =>
    md.push(`| ${title} | ${armStats.map(pick).join(' | ')} |`)
  line('Số lượt (yêu cầu)', (s) => String(s.n))
  line('Job thành công', (s) => `${s.succeeded}/${s.n}`)
  line('Đúng schema ngay lần đầu (cả 2 sơ đồ)', (s) => `${s.schemaValidFirst}/${s.n}`)
  line('Sạch lint, không cần sửa (cả 2 sơ đồ)', (s) => `${s.lintCleanNoRepair}/${s.n}`)
  line('Job có vòng sửa lỗi', (s) => `${s.withRepair}/${s.n}`)
  line('Thành công kèm cảnh báo nhẹ', (s) => `${s.withWarnings}/${s.succeeded}`)
  line('Writer lỗi → dùng câu gốc', (s) => (s.arm === 'direct' ? '–' : `${s.writerFallbacks}/${s.n}`))
  line('Số câu hỏi (trung vị)', (s) => (s.arm === 'clarify-writer' ? fmt(s.questions) : '–'))
  line('Số từ của prompt gửi model fine-tune (trung vị)', (s) => fmt(s.promptWords))
  line('Actor / use case (trung vị, job thành công)', (s) => `${fmt(s.actors)} / ${fmt(s.useCases)}`)
  line('Class (trung vị)', (s) => fmt(s.classes))
  line('Quan hệ UC / class (trung vị)', (s) => `${fmt(s.ucRelations)} / ${fmt(s.classRelations)}`)
  line('Tổng phần tử (trung vị)', (s) => fmt(s.totalElements))
  line('Thời gian writer, giây (trung vị)', (s) => (s.arm === 'direct' ? '–' : fmt(seconds(s.writerWallMs))))
  line('Thời gian job, giây (trung vị)', (s) => fmt(seconds(s.jobTotalMs)))
  line('Tới khi có sơ đồ, giây (trung vị)', (s) => fmt(seconds(s.timeToDiagramMs)))
  line('Lượt gọi trả từ cache / dùng fallback', (s) => `${s.cacheHits} / ${s.fallbackCalls}`)

  // Paired.
  md.push(
    '',
    '## So sánh cặp theo từng yêu cầu',
    '',
    '| Cặp | Chỉ số | Thắng | Hoà | Thua | p (dấu, 2 phía) | Kết luận |',
    '|---|---|---:|---:|---:|---:|---|',
  )
  const pairTitle = (a: Arm, b: Arm) => `${ARM_TITLE[a]} → ${ARM_TITLE[b]}`
  const add = (a: Arm, b: Arm, name: string, paired: Paired, decides: boolean, medianDiff: number | null) => {
    const said = decides ? verdict(paired) : 'descriptive'
    csvRows.push([
      'paired',
      '',
      `${a}->${b}`,
      name,
      medianDiff,
      paired.wins,
      paired.ties,
      paired.losses,
      Number(paired.p.toFixed(4)),
      said,
    ])
    md.push(
      `| ${pairTitle(a, b)} | ${name}${medianDiff === null ? '' : ` (Δ trung vị ${fmt(name === 'timeToDiagramMs' ? seconds(medianDiff) : medianDiff)}${name === 'timeToDiagramMs' ? ' s' : ''})`} | ${paired.wins} | ${paired.ties} | ${paired.losses} | ${paired.p.toFixed(3)} | ${decides ? said : 'chỉ mô tả'} |`,
    )
  }
  for (const [a, b, decides] of PAIRS) {
    for (const name of DECISION)
      add(a, b, name, pairedCounts(byRequest(rows, a, name), byRequest(rows, b, name), true), decides, null)
    for (const [name, higher] of DESCRIPTIVE) {
      const first = byRequest(rows, a, name)
      const second = byRequest(rows, b, name)
      const diffs = [...first].flatMap(([id, x]) => (second.has(id) ? [second.get(id)! - x] : []))
      add(a, b, name, pairedCounts(first, second, higher), false, median(diffs))
    }
  }
  md.push(
    '',
    'Thắng = nhánh sau tốt hơn nhánh trước trên cùng yêu cầu. Kết luận theo protocol §6: "helps"/"hurts" khi p < 0,05 (kiểm định dấu chính xác, bỏ cặp hoà), còn lại "no evidence of a difference". Cặp Thẳng → A+B chỉ để tham khảo.',
    '',
  )
  await writeFile(`${base}-summary.csv`, toCsv(csvRows))
  await writeMarkdown(`${base}-summary.md`, md.join('\n'))
  console.log(md.join('\n'))
  console.log(`\nWrote ${base}-summary.csv and ${base}-summary.md`)
}

main().catch((error: unknown) => {
  console.error(error)
  process.exit(1)
})

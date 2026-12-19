/**
 * Tables of the W15.4 writer comparison (protocol §6–§7), from `<day>-writer-ft-<label>-jobs.csv` (run.ts) and
 * `-scores.csv` (`py -m uml_eval.writer_ft_eval score`), written as `-summary.csv` (every number, one per row) and
 * `-summary.md`, and printed:
 *
 *   npm run eval:writer-ft:summary -w e2e -- --label uml-qwen3-8b-v1.1 --day <day the run started>
 *
 * `--no-write` only prints (a dry run on the mock stack, WRITER_FT_OUT pointing at its CSVs). The two CSVs must hold the
 * same runs, every arm all 44 inputs (`--partial` lifts this for a dry run, and says so in the output). When the run's
 * texts are on this machine, the near-duplicate count of every row is recomputed from the stored IR with the W15.1 rule
 * and a row that differs stops the summary.
 */
import { existsSync, readFileSync } from 'node:fs'
import { writeFile } from 'node:fs/promises'
import {
  median,
  pairedCounts,
  readTable,
  toCsv,
  verdict,
  writeMarkdown,
  type Cell,
  type Paired,
} from '../short-requests/lib'
import { nearDuplicates } from '../writer-dev/lib'
import { ARMS, COMPARISONS, INPUT_COUNT, runFiles, useCaseNames, type Arm, type FinalIr } from './lib'

type Row = Record<string, string>

const argv = process.argv.slice(2)
const value = (name: string): string | undefined => {
  const index = argv.indexOf(`--${name}`)
  return index === -1 ? undefined : argv[index + 1]
}

/** Primary metric, then the secondary decision metrics (protocol §6): [column, larger is better]. */
export const PRIMARY = 'useCasesF1'
const DECISION: readonly [string, boolean][] = [
  [PRIMARY, true],
  ['classesF1', true],
  ['succeeded', true],
]
/** Reported paired, without a verdict. */
const DESCRIPTIVE: readonly [string, boolean][] = [
  ['actorsF1', true],
  ['ucRelationsF1', true],
  ['attributesF1', true],
  ['classRelationsF1', true],
  ['lintCleanNoRepair', true],
  ['repairRounds', false],
  ['nearDuplicatePairs', false],
  ['writerWallMs', false],
  ['writerTokensOut', false],
  ['timeToDiagramMs', false],
]
const ARM_TITLE: Record<Arm, string> = {
  direct: 'Thẳng',
  'writer-1.1': 'Writer-1.1 (prompt)',
  'writer-ft': 'Writer-ft',
}

const num = (v: string | undefined): number | null => (v === undefined || v === '' ? null : Number(v))
const bool = (v: string | undefined): number => (v === 'true' ? 1 : 0)
const fmt = (v: number | null, digits = 0): string => (v === null || Number.isNaN(v) ? '–' : v.toFixed(digits))
const mean = (values: number[]): number | null =>
  values.length ? values.reduce((a, b) => a + b, 0) / values.length : null
const seconds = (ms: number | null): number | null => (ms === null ? null : ms / 1000)

/** One number per run for a metric: booleans as 0/1, a failed job's missing count as null. */
function metricOf(row: Row, name: string): number | null {
  if (name === 'succeeded') return row.status === 'succeeded' ? 1 : 0
  if (name === 'lintCleanNoRepair') return bool(row.lintCleanNoRepair)
  return num(row[name])
}

function byInput(rows: Row[], arm: Arm, name: string): Map<string, number> {
  const out = new Map<string, number>()
  for (const row of rows.filter((r) => r.arm === arm)) {
    const v = metricOf(row, name)
    if (v !== null) out.set(row.inputId!, v)
  }
  return out
}

function joinRuns(jobs: Row[], scores: Row[], partial: boolean): Row[] {
  const key = (r: Row) => `${r.inputId}:${r.arm}`
  const scoreByKey = new Map(scores.map((s) => [key(s), s]))
  if (scoreByKey.size !== scores.length || new Set(jobs.map(key)).size !== jobs.length) {
    throw new Error('a run appears twice in the jobs or scores CSV')
  }
  const rows = jobs.map((job) => {
    const score = scoreByKey.get(key(job))
    if (!score || score.jobId !== job.jobId) throw new Error(`${key(job)}: no score row for job ${job.jobId}`)
    return { ...job, ...score }
  })
  if (rows.length !== scores.length) throw new Error('the scores CSV has runs the jobs CSV does not')
  for (const arm of ARMS) {
    const count = rows.filter((r) => r.arm === arm).length
    if (count !== INPUT_COUNT && !partial) throw new Error(`arm ${arm} has ${count} runs, ${INPUT_COUNT} expected`)
  }
  return rows
}

/** The W15.1 near-duplicate count again, from the stored IR (when the run's texts are here). */
function recheckNearDuplicates(rows: Row[], irFile: string): number {
  if (!existsSync(irFile)) return 0
  const irByJob = new Map<string, FinalIr | null>()
  for (const line of readFileSync(irFile, 'utf8').split('\n').filter(Boolean)) {
    const record = JSON.parse(line) as { jobId: string; finalIr: FinalIr | null }
    irByJob.set(record.jobId, record.finalIr)
  }
  for (const row of rows) {
    if (row.status !== 'succeeded') continue
    const pairs = nearDuplicates(useCaseNames(irByJob.get(row.jobId!) ?? null)).pairs
    if (String(pairs) !== row.nearDuplicatePairs) {
      throw new Error(`${row.inputId} ${row.arm}: nearDuplicatePairs ${row.nearDuplicatePairs}, the IR gives ${pairs}`)
    }
  }
  return rows.filter((r) => r.status === 'succeeded').length
}

async function main(): Promise<void> {
  const label = value('label') ?? 'model'
  const day = value('day') ?? new Date().toISOString().slice(0, 10)
  const partial = argv.includes('--partial')
  const files = runFiles(day, label)
  const jobs = readTable(readFileSync(files.jobs, 'utf8'))
  const scores = readTable(readFileSync(files.scores, 'utf8'))
  const rows = joinRuns(jobs, scores, partial)
  const rechecked = recheckNearDuplicates(rows, files.ir)
  const csvRows: Cell[][] = [['kind', 'scope', 'arm', 'metric', 'value', 'wins', 'ties', 'losses', 'p', 'verdict']]
  const md: string[] = [
    `# So sánh writer: thẳng / writer-1.1 / writer-ft — ${label}, ${day}`,
    '',
    `Nguồn: \`${files.jobs.split(/[\\/]/).pop()}\` (${jobs.length} lượt) và \`${files.scores.split(/[\\/]/).pop()}\` (điểm so với IR gold của tập test \`uml-v1.1.0\`, \`metrics.score_ir\`). Protocol: \`2026-12-03-writer-ft-protocol.md\`.${partial ? ' **Chạy thử một phần (--partial): không dùng để kết luận.**' : ''}${rechecked ? ` Số cặp use case gần trùng của ${rechecked} lượt thành công đã được tính lại từ IR lưu riêng, khớp CSV.` : ''}`,
    '',
    '## Theo nhánh',
    '',
    `| Chỉ số | ${ARMS.map((a) => ARM_TITLE[a]).join(' | ')} |`,
    `|---|${ARMS.map(() => '---:').join('|')}|`,
  ]
  const armRows = (arm: Arm) => rows.filter((r) => r.arm === arm)
  const line = (
    title: string,
    metric: string,
    compute: (rs: Row[], arm: Arm) => number | null,
    digits = 0,
    show?: (v: number | null) => string,
  ) => {
    const values = ARMS.map((arm) => compute(armRows(arm), arm))
    ARMS.forEach((arm, i) =>
      csvRows.push([
        'arm',
        'all',
        arm,
        metric,
        values[i] === null ? null : Number(values[i]!.toFixed(4)),
        '',
        '',
        '',
        '',
        '',
      ]),
    )
    md.push(`| ${title} | ${values.map((v) => (show ? show(v) : fmt(v, digits))).join(' | ')} |`)
  }
  const count = (test: (r: Row) => boolean) => (rs: Row[]) => rs.filter(test).length
  const meanOf = (name: string) => (rs: Row[]) =>
    mean(rs.map((r) => metricOf(r, name)).filter((v): v is number => v !== null))
  const medianOf = (name: string) => (rs: Row[]) =>
    median(rs.map((r) => metricOf(r, name)).filter((v): v is number => v !== null))
  const writerOnly = (f: (rs: Row[]) => number | null) => (rs: Row[], arm: Arm) => (arm === 'direct' ? null : f(rs))
  const micro = (rs: Row[]) => {
    const tp = rs.reduce((s, r) => s + Number(r.useCasesTp), 0)
    const predicted = rs.reduce((s, r) => s + Number(r.useCasesPredicted), 0)
    const gold = rs.reduce((s, r) => s + Number(r.useCasesGold), 0)
    const p = predicted ? tp / predicted : 0
    const r = gold ? tp / gold : 0
    return p + r ? (2 * p * r) / (p + r) : 0
  }

  line('Số lượt', 'runs', (rs) => rs.length)
  line('Bản đề viết được (writer)', 'draftsOk', writerOnly(count((r) => r.draftOutcome === 'ok')))
  line(
    'Dùng lại câu ngắn vì writer lỗi',
    'shortFallback',
    writerOnly(count((r) => r.promptSource === 'short-fallback')),
  )
  line('Số chữ đưa vào model sinh, trung vị', 'promptWords', medianOf('promptWords'))
  line(
    'Job thành công',
    'succeeded',
    count((r) => r.status === 'succeeded'),
  )
  line(
    'JSON đúng schema ngay lần đầu (cả 2 sơ đồ)',
    'schemaValidFirst',
    count((r) => r.schemaValidFirst === 'true'),
  )
  line(
    'Sạch lint không cần sửa (cả 2 sơ đồ)',
    'lintCleanNoRepair',
    count((r) => r.lintCleanNoRepair === 'true'),
  )
  line('Vòng sửa (repair), tổng', 'repairRoundsTotal', (rs) => rs.reduce((s, r) => s + Number(r.repairRounds), 0))
  line('**F1 use case (chính)**, trung bình', 'useCasesF1Mean', meanOf(PRIMARY), 3)
  line('F1 use case, trung vị', 'useCasesF1Median', medianOf(PRIMARY), 3)
  line('F1 use case, micro (tổng tp/dự đoán/gold)', 'useCasesF1Micro', micro, 3)
  line('F1 actor, trung bình', 'actorsF1Mean', meanOf('actorsF1'), 3)
  line('F1 quan hệ use case (có loại), trung bình', 'ucRelationsF1Mean', meanOf('ucRelationsF1'), 3)
  line('F1 class, trung bình', 'classesF1Mean', meanOf('classesF1'), 3)
  line('F1 thuộc tính, trung bình', 'attributesF1Mean', meanOf('attributesF1'), 3)
  line('F1 quan hệ class (có loại), trung bình', 'classRelationsF1Mean', meanOf('classRelationsF1'), 3)
  line('Use case mỗi sơ đồ, trung vị (job thành công)', 'useCasesMedian', medianOf('useCases'))
  line('Cặp use case gần trùng, tổng', 'nearDuplicatePairsTotal', (rs) =>
    rs.reduce((s, r) => s + (num(r.nearDuplicatePairs) ?? 0), 0),
  )
  line(
    'Lượt có ≥ 1 cặp gần trùng',
    'nearDuplicateRuns',
    count((r) => (num(r.nearDuplicatePairs) ?? 0) > 0),
  )
  line(
    'Thời gian writer, giây, trung vị',
    'writerWallS',
    writerOnly((rs) => seconds(medianOf('writerWallMs')(rs))),
    1,
  )
  line('Lượt gọi writer mỗi bản đề, trung vị', 'writerCalls', writerOnly(medianOf('writerCalls')))
  line('Token writer vào, trung vị', 'writerTokensIn', writerOnly(medianOf('writerTokensIn')))
  line('Token writer ra, trung vị', 'writerTokensOut', writerOnly(medianOf('writerTokensOut')))
  line('Thời gian job, giây, trung vị', 'jobTotalS', (rs) => seconds(medianOf('jobTotalMs')(rs)), 1)
  line('Tới khi có sơ đồ, giây, trung vị', 'timeToDiagramS', (rs) => seconds(medianOf('timeToDiagramMs')(rs)), 1)
  line('Lượt gọi trả từ cache', 'cacheHits', (rs) => rs.reduce((s, r) => s + Number(r.cacheHits), 0))
  line('Lượt gọi dùng fallback', 'fallbackCalls', (rs) => rs.reduce((s, r) => s + Number(r.fallbackCalls), 0))

  // F1 use case by language and slice (description only).
  md.push(
    '',
    '## F1 use case theo ngôn ngữ và nhóm nguồn (trung bình, chỉ mô tả)',
    '',
    `| Nhóm | n | ${ARMS.map((a) => ARM_TITLE[a]).join(' | ')} |`,
    `|---|---:|${ARMS.map(() => '---:').join('|')}|`,
  )
  const groups: [string, (r: Row) => boolean][] = [
    ['language=en', (r) => r.language === 'en'],
    ['language=vi', (r) => r.language === 'vi'],
    ['slice=test-seed-golden', (r) => r.slice === 'test-seed-golden'],
    ['slice=seen-domain', (r) => r.slice === 'seen-domain'],
    ['slice=unseen-domain', (r) => r.slice === 'unseen-domain'],
  ]
  for (const [scope, test] of groups) {
    const values = ARMS.map((arm) => meanOf(PRIMARY)(armRows(arm).filter(test)))
    const n = armRows('writer-ft').filter(test).length
    ARMS.forEach((arm, i) =>
      csvRows.push([
        'arm',
        scope,
        arm,
        'useCasesF1Mean',
        values[i] === null ? null : Number(values[i]!.toFixed(4)),
        '',
        '',
        '',
        '',
        '',
      ]),
    )
    md.push(`| ${scope} | ${n} | ${values.map((v) => fmt(v, 3)).join(' | ')} |`)
  }

  // Paired, per input.
  md.push(
    '',
    '## So sánh cặp theo từng đầu vào',
    '',
    '| Cặp | Chỉ số | Thắng | Hoà | Thua | p (dấu, 2 phía) | Kết luận |',
    '|---|---|---:|---:|---:|---:|---|',
  )
  const said = (paired: Paired, a: Arm, b: Arm): string => {
    const v = verdict(paired)
    return v === 'helps' ? `${b} better` : v === 'hurts' ? `${a} better` : v
  }
  for (const [a, b] of COMPARISONS) {
    const add = (name: string, higher: boolean, decides: boolean) => {
      const first = byInput(rows, a, name)
      const second = byInput(rows, b, name)
      if (name.startsWith('writer') && a === 'direct') return // the direct arm has no writer
      const paired = pairedCounts(first, second, higher)
      const diffs = [...first].flatMap(([id, x]) => (second.has(id) ? [second.get(id)! - x] : []))
      const verdictText = decides ? said(paired, a, b) : 'descriptive'
      csvRows.push([
        'paired',
        'all',
        `${a}->${b}`,
        name,
        median(diffs),
        paired.wins,
        paired.ties,
        paired.losses,
        Number(paired.p.toFixed(4)),
        verdictText,
      ])
      const delta = median(diffs)
      md.push(
        `| ${ARM_TITLE[a]} → ${ARM_TITLE[b]} | ${name === PRIMARY ? `**${name}**` : name} (Δ trung vị ${fmt(delta, name.endsWith('F1') ? 3 : 0)}) | ${paired.wins} | ${paired.ties} | ${paired.losses} | ${paired.p.toFixed(3)} | ${decides ? verdictText : 'chỉ mô tả'} |`,
      )
    }
    for (const [name, higher] of DECISION) add(name, higher, true)
    for (const [name, higher] of DESCRIPTIVE) add(name, higher, false)
  }
  md.push(
    '',
    'Thắng = nhánh sau tốt hơn nhánh trước trên cùng đầu vào (với thời gian, token, vòng sửa, cặp gần trùng: thấp hơn là tốt hơn). Kết luận theo protocol §6: "<nhánh> better" khi p < 0,05 (kiểm định dấu chính xác hai phía, bỏ cặp hoà), còn lại "no evidence of a difference". Chỉ số chính là F1 use case; F1 class và job thành công là phụ. Điểm tuyệt đối thấp vì câu ngắn mang ít thông tin hơn văn bản gold (protocol §8): chỉ đọc so sánh.',
    '',
  )
  const text = md.join('\n')
  console.log(text)
  if (argv.includes('--no-write')) return
  await writeFile(files.summaryCsv, toCsv(csvRows))
  await writeMarkdown(files.summaryMd, text)
  console.log(`\nWrote ${files.summaryCsv} and ${files.summaryMd}`)
}

main().catch((error: unknown) => {
  console.error(error)
  process.exit(1)
})

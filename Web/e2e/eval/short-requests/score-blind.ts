/**
 * Scores the filled blinded sheet of a short-request run: per arm, and paired per request on the mean of the two
 * ratings. Unrated rows are counted, never filled in.
 *
 *   npx tsx eval/short-requests/score-blind.ts --label uml-qwen3-8b-v1.1 --day 2026-12-01
 *
 * Writes <base>-blind-scores.csv and -blind-scores.md.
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
} from './lib'

const value = (argv: string[], name: string): string => {
  const index = argv.indexOf(`--${name}`)
  const found = index === -1 ? undefined : argv[index + 1]
  if (found === undefined) throw new Error(`--${name} is required`)
  return found
}

const rating = (text: string | undefined): number | null => {
  const n = Number(text)
  return text && Number.isInteger(n) && n >= 1 && n <= 5 ? n : null
}

async function main(): Promise<void> {
  const argv = process.argv.slice(2)
  const base = join(MEASUREMENTS, `${value(argv, 'day')}-short-requests-${value(argv, 'label')}`)
  const sheet = readTable(readFileSync(join(`${base}-blind`, 'sheet.csv'), 'utf8'))
  const key = new Map(readTable(readFileSync(`${base}-blind-key.csv`, 'utf8')).map((r) => [r.code, r]))
  const jobs = readTable(readFileSync(`${base}-jobs.csv`, 'utf8'))

  type Scored = { requestId: string; arm: Arm; usecase: number | null; klass: number | null; mean: number | null }
  const scored: Scored[] = sheet.map((row) => {
    const entry = key.get(row.code)
    if (!entry) throw new Error(`code ${row.code} is not in the key`)
    const usecase = rating(row.fitUsecase)
    const klass = rating(row.fitClass)
    return {
      requestId: entry.requestId ?? '',
      arm: entry.arm as Arm,
      usecase,
      klass,
      mean: usecase !== null && klass !== null ? (usecase + klass) / 2 : null,
    }
  })
  const rows: Cell[][] = [['section', 'arm', 'pair', 'metric', 'value', 'wins', 'ties', 'losses', 'p', 'verdict']]
  const md = ['# Chấm mù — kết quả', '', `Nguồn: \`${base.slice(MEASUREMENTS.length + 1)}-blind/sheet.csv\` + key.`, '']
  md.push(
    '| Nhánh | Đã chấm | Job lỗi (không có sơ đồ) | Use case TB | Class TB | Trung bình 2 sơ đồ (trung vị) |',
    '|---|---:|---:|---:|---:|---:|',
  )
  for (const arm of ARMS) {
    const own = scored.filter((s) => s.arm === arm)
    const rated = own.filter((s) => s.mean !== null)
    const failed = jobs.filter((j) => j.arm === arm && j.status !== 'succeeded').length
    const avg = (values: number[]) => (values.length ? values.reduce((a, b) => a + b, 0) / values.length : null)
    const uc = avg(rated.map((s) => s.usecase!))
    const cl = avg(rated.map((s) => s.klass!))
    const med = median(rated.map((s) => s.mean!))
    rows.push(['arm', arm, '', 'rated', rated.length, null, null, null, null, null])
    rows.push(['arm', arm, '', 'unrated', own.length - rated.length, null, null, null, null, null])
    rows.push(['arm', arm, '', 'failedJobs', failed, null, null, null, null, null])
    rows.push(['arm', arm, '', 'meanUsecase', uc === null ? null : Number(uc.toFixed(2)), null, null, null, null, null])
    rows.push(['arm', arm, '', 'meanClass', cl === null ? null : Number(cl.toFixed(2)), null, null, null, null, null])
    rows.push(['arm', arm, '', 'medianMean', med, null, null, null, null, null])
    md.push(
      `| ${arm} | ${rated.length}/${own.length} | ${failed} | ${uc?.toFixed(2) ?? '–'} | ${cl?.toFixed(2) ?? '–'} | ${med ?? '–'} |`,
    )
  }
  md.push('', '| Cặp | Thắng | Hoà | Thua | p | Kết luận |', '|---|---:|---:|---:|---:|---|')
  const byRequest = (arm: Arm) =>
    new Map(scored.filter((s) => s.arm === arm && s.mean !== null).map((s) => [s.requestId, s.mean!]))
  for (const [a, b] of [
    ['direct', 'writer'],
    ['writer', 'clarify-writer'],
  ] as [Arm, Arm][]) {
    const paired = pairedCounts(byRequest(a), byRequest(b), true)
    const said = verdict(paired)
    rows.push([
      'paired',
      '',
      `${a}->${b}`,
      'meanFit',
      null,
      paired.wins,
      paired.ties,
      paired.losses,
      Number(paired.p.toFixed(4)),
      said,
    ])
    md.push(`| ${a} → ${b} | ${paired.wins} | ${paired.ties} | ${paired.losses} | ${paired.p.toFixed(3)} | ${said} |`)
  }
  md.push(
    '',
    'Một người chấm (tác giả), thang 1–5 tự đặt, chưa kiểm độ tin cậy giữa người chấm — chỉ là tín hiệu định tính.',
    '',
  )
  await writeFile(`${base}-blind-scores.csv`, toCsv(rows))
  await writeMarkdown(`${base}-blind-scores.md`, md.join('\n'))
  console.log(md.join('\n'))
}

main().catch((error: unknown) => {
  console.error(error)
  process.exit(1)
})

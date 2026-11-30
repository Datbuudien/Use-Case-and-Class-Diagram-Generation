/**
 * Builds the blinded rating sheet of a short-request run (protocol §8, optional): every generated pair of diagrams
 * under a random code, the arm hidden. The rater gets only the -blind/ folder; the key stays beside it.
 *
 *   npx tsx eval/short-requests/blind.ts --label uml-qwen3-8b-v1.1 --day 2026-12-01 --seed 1412
 *
 * Writes <base>-blind/sheet.csv (one row per code: the request, the two files, empty ratings), <base>-blind/items/
 * (<code>-usecase.puml, <code>-class.puml) and <base>-blind-key.csv (code → request, arm). A job that failed has no
 * diagram and is not on the sheet; the scoring script counts it per arm.
 */
import { copyFileSync, existsSync, readFileSync } from 'node:fs'
import { mkdir, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { loadRequests, MEASUREMENTS, readTable, seededRandom, toCsv, writeMarkdown, type Cell } from './lib'

const value = (argv: string[], name: string, fallback?: string): string => {
  const index = argv.indexOf(`--${name}`)
  const found = index === -1 ? fallback : argv[index + 1]
  if (found === undefined) throw new Error(`--${name} is required`)
  return found
}

async function main(): Promise<void> {
  const argv = process.argv.slice(2)
  const label = value(argv, 'label')
  const day = value(argv, 'day')
  const random = seededRandom(Number(value(argv, 'seed', '1412')))
  const base = join(MEASUREMENTS, `${day}-short-requests-${label}`)
  const diagrams = `${base}-diagrams`
  const folder = `${base}-blind`
  if (existsSync(join(folder, 'sheet.csv'))) throw new Error(`${folder}/sheet.csv exists: ratings may already be in it`)
  await mkdir(join(folder, 'items'), { recursive: true })

  const { requests } = loadRequests()
  const text = new Map(requests.map((r) => [r.id, r.text]))
  const runs = readTable(readFileSync(`${base}-jobs.csv`, 'utf8')).filter((r) => r.status === 'succeeded')
  const codes = new Set<string>()
  const newCode = () => {
    for (;;) {
      const code = Math.floor(random() * 36 ** 4)
        .toString(36)
        .toUpperCase()
        .padStart(4, '0')
      if (!codes.has(code)) {
        codes.add(code)
        return code
      }
    }
  }
  const sheet: Cell[][] = [
    ['code', 'requestId', 'request', 'usecaseFile', 'classFile', 'fitUsecase', 'fitClass', 'note'],
  ]
  const key: Cell[][] = [['code', 'requestId', 'arm', 'jobId']]
  // Grouped by request, so the rater judges each request's diagrams side by side; shuffled within a request.
  for (const request of requests) {
    const own = runs.filter((r) => r.requestId === request.id)
    for (let i = own.length - 1; i > 0; i--) {
      const j = Math.floor(random() * (i + 1))
      ;[own[i], own[j]] = [own[j]!, own[i]!]
    }
    for (const run of own) {
      const code = newCode()
      const files: string[] = []
      for (const kind of ['usecase', 'class']) {
        const source = join(diagrams, `${run.requestId}-${run.arm}-${kind}.puml`)
        if (existsSync(source)) {
          copyFileSync(source, join(folder, 'items', `${code}-${kind}.puml`))
          files.push(`items/${code}-${kind}.puml`)
        } else files.push('')
      }
      sheet.push([code, run.requestId, text.get(run.requestId ?? '') ?? '', files[0], files[1], '', '', ''])
      key.push([code, run.requestId, run.arm, run.jobId])
    }
  }
  await writeFile(join(folder, 'sheet.csv'), toCsv(sheet))
  await writeMarkdown(
    join(folder, 'README.md'),
    [
      '# Chấm mù sơ đồ',
      '',
      'Mỗi dòng của `sheet.csv` là một cặp sơ đồ (use case + class) sinh từ câu yêu cầu ở cột `request`; không ghi cách sinh.',
      'Mở hai file trong `items/` (PlantUML: VS Code extension, plantuml.com hoặc `java -jar plantuml.jar`), rồi điền:',
      '',
      '- `fitUsecase`, `fitClass`: 1–5, sơ đồ hợp với câu yêu cầu đến đâu (1 = sai/thiếu hẳn, 3 = dùng được nhưng thiếu hoặc thừa nhiều, 5 = đúng ý, đủ cho hệ thống nhỏ đó).',
      '- `note`: tuỳ ý.',
      '',
      'Chấm hết các dòng của một yêu cầu rồi mới sang yêu cầu khác; không mở file key.',
      '',
    ].join('\n'),
  )
  await writeFile(`${base}-blind-key.csv`, toCsv(key))
  console.log(`Wrote ${sheet.length - 1} items to ${folder}/ and the key to ${base}-blind-key.csv`)
}

main().catch((error: unknown) => {
  console.error(error)
  process.exit(1)
})

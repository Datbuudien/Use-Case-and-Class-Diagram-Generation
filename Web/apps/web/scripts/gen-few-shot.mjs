// Writes src/features/ai/few-shot-examples.json: the requirements of the dataset's few-shot samples, the only ones the
// examples menu of the AI panel may offer (ml/schema/samples/split_manifest.json — test seeds must never be shown as
// examples, or they would stop being unseen). The web bundle, including its Docker build, cannot read ml/, so the
// list is generated here and checked: `npm run check:few-shot -w apps/web` (and a unit test) fail when it drifts.
//
//   node scripts/gen-few-shot.mjs           # write
//   node scripts/gen-few-shot.mjs --check   # exit 1 when the file is out of date
import { readFileSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const samplesDir = path.resolve(here, '../../../../ml/schema/samples')
const target = path.resolve(here, '../src/features/ai/few-shot-examples.json')

export function buildExamples(dir = samplesDir) {
  const manifest = JSON.parse(readFileSync(path.join(dir, 'split_manifest.json'), 'utf8'))
  return manifest.few_shot.map((id) => {
    const sample = JSON.parse(readFileSync(path.join(dir, `${id}.json`), 'utf8'))
    return { id, domain: sample.domain, language: sample.language, requirements: sample.requirements }
  })
}

const isMain = process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)
if (isMain) {
  const content = `${JSON.stringify(buildExamples(), null, 2)}\n`
  if (process.argv.includes('--check')) {
    let current = ''
    try {
      current = readFileSync(target, 'utf8')
    } catch {
      // Missing counts as out of date.
    }
    if (current !== content) {
      console.error(`${path.relative(process.cwd(), target)} is out of date: run npm run gen:few-shot -w apps/web`)
      process.exit(1)
    }
  } else {
    writeFileSync(target, content)
    console.log(`Wrote ${path.relative(process.cwd(), target)}`)
  }
}

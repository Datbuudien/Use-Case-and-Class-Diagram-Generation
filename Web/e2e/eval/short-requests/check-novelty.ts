/**
 * Checks that no short request of the experiment is in a domain the dataset already covers.
 *
 * Scans every JSON/JSONL file under ml/data-pipeline and ml/schema/samples, collects the requirement texts
 * (`requirements` fields and `<requirements>` blocks inside prompts) and the `domain` labels, and reports for each
 * request the hits of its domain terms — regexes matched at a word start of the NFC-normalised, lower-cased text, as
 * in docs/study/check_novelty.py. It also lists the domains of the test split of uml-v1.1.0 (from the candidate
 * sources) and of the samples, which the requests' domains must stay out of (checked by hand in the protocol).
 *
 * Exit code 1 when any term is found. The dataset is not in git, so the report is the record:
 *
 *   npx tsx eval/short-requests/check-novelty.ts --out ../docs/measurements/2026-11-30-short-requests-novelty.md
 *
 * Another set of requests (`--requests <file>`, default this experiment's) can be checked the same way, and kept out
 * of the domains of earlier sets too (`--avoid <file>[,<file>…]`): their request texts, domain labels and domain terms
 * then count as hits as well (W15.1 writer dev set against the W14.4 requests).
 */
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'
import { loadRequestSet, REPO, REQUESTS_FILE, writeMarkdown, type DomainRequest } from './lib'

const ROOTS = ['ml/data-pipeline', 'ml/schema/samples']
const REQUIREMENTS_BLOCK = /<requirements>([\s\S]*?)<\/requirements>/g

function* files(dir: string): Generator<string> {
  for (const name of readdirSync(dir)) {
    const path = join(dir, name)
    if (statSync(path).isDirectory()) yield* files(path)
    else if (name.endsWith('.json') || name.endsWith('.jsonl')) yield path
  }
}

const unescapeXml = (text: string) => text.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&')

function collect(value: unknown, texts: Set<string>, domains: Set<string>): void {
  if (typeof value === 'string') {
    for (const match of value.matchAll(REQUIREMENTS_BLOCK)) texts.add(unescapeXml(match[1]!.trim()))
  } else if (Array.isArray(value)) {
    for (const item of value) collect(item, texts, domains)
  } else if (value && typeof value === 'object') {
    for (const [key, item] of Object.entries(value)) {
      if (key === 'requirements' && typeof item === 'string') texts.add(item.trim())
      else if (key === 'domain' && typeof item === 'string') domains.add(item.trim())
      else collect(item, texts, domains)
    }
  }
}

const normalise = (text: string) => text.normalize('NFC').toLowerCase()
// A term matches at a word start: preceded by the start or by a character that is not a letter or digit.
const termPattern = (term: string) => new RegExp(`(^|[^\\p{L}\\p{N}])${normalise(term)}`, 'u')

/** Domains of the released dataset's splits, from the candidate sources the release was built from. */
function splitDomains(): Map<string, Set<string>> {
  const datasets = join(REPO, 'ml', 'data-pipeline', 'datasets')
  const records = readFileSync(join(datasets, 'uml-v1.1.0', 'records.jsonl'), 'utf8')
    .split('\n')
    .filter(Boolean)
    .map((line) => JSON.parse(line) as { sourceId: string; split: string })
  const splitOf = new Map(records.map((r) => [r.sourceId, r.split]))
  const result = new Map<string, Set<string>>()
  for (const line of readFileSync(join(datasets, 'uml-v1.1-candidate', 'sources.jsonl'), 'utf8').split('\n')) {
    if (!line.trim()) continue
    const source = JSON.parse(line) as { sourceId: string; sample?: { domain?: string } }
    const split = splitOf.get(source.sourceId)
    const domain = source.sample?.domain
    if (!split || !domain) continue
    if (!result.has(split)) result.set(split, new Set())
    result.get(split)!.add(domain)
  }
  return result
}

/** What an earlier set of requests says about its domains: each request's text, domain label and terms. */
function avoidedTexts(files: string[]): string[] {
  const texts: string[] = []
  for (const file of files) {
    for (const request of loadRequestSet(file).requests as DomainRequest[]) {
      texts.push(request.text, request.domain, ...request.terms)
    }
  }
  return texts.map(normalise)
}

async function main(): Promise<void> {
  const option = (name: string): string | null => {
    const index = process.argv.indexOf(`--${name}`)
    return index === -1 ? null : (process.argv[index + 1] ?? null)
  }
  const out = option('out')
  const requestsFile = option('requests') ?? REQUESTS_FILE
  const avoidFiles = (option('avoid') ?? '').split(',').filter(Boolean)
  const { requests, sha256 } = loadRequestSet(requestsFile)
  const avoided = avoidedTexts(avoidFiles)
  const texts = new Set<string>()
  const domains = new Set<string>()
  let scanned = 0
  for (const root of ROOTS) {
    for (const path of files(join(REPO, root))) {
      scanned++
      const raw = readFileSync(path, 'utf8')
      if (path.endsWith('.jsonl')) {
        for (const line of raw.split('\n')) if (line.trim()) collect(JSON.parse(line), texts, domains)
      } else {
        collect(JSON.parse(raw), texts, domains)
      }
    }
  }
  const lowerTexts = [...texts].map(normalise)
  const lowerDomains = [...domains].map(normalise)
  const splits = splitDomains()
  const samples = readdirSync(join(REPO, 'ml', 'schema', 'samples'))
    .filter((name) => /^sample_\d+\.json$/.test(name))
    .map(
      (name) =>
        (JSON.parse(readFileSync(join(REPO, 'ml', 'schema', 'samples', name), 'utf8')) as { domain: string }).domain,
    )

  const own = requestsFile === REQUESTS_FILE
  const shown = (file: string) => `\`${relative(join(REPO, 'Web'), file).replace(/\\/g, '/')}\``
  const lines: string[] = [
    own ? '# Novelty check of the short requests' : `# Novelty check of ${shown(requestsFile)}`,
    '',
    `Generated by \`Web/e2e/eval/short-requests/check-novelty.ts\` on ${new Date().toISOString().slice(0, 10)}; do not edit by hand.`,
    '',
    `- ${own ? '`requests.json`' : shown(requestsFile)} SHA-256: \`${sha256}\``,
    `- Roots: ${ROOTS.map((r) => `\`${r}\``).join(', ')} — ${scanned} JSON/JSONL files, ${texts.size} distinct requirement texts, ${domains.size} distinct domain labels`,
    `- Test split domains (uml-v1.1.0): ${[...(splits.get('test') ?? [])].sort().join(', ')}`,
    `- Train split domains: ${[...(splits.get('train') ?? [])].sort().join(', ')}`,
    `- Sample domains (\`ml/schema/samples\`): ${[...new Set(samples)].sort().join(', ')}`,
    `- All domain labels found: ${[...domains].sort().join(', ')}`,
    ...(avoidFiles.length > 0
      ? [
          `- Earlier request sets kept out: ${avoidFiles.map(shown).join(', ')} — their texts, domain labels and terms (${avoided.length} strings)`,
        ]
      : []),
    avoidFiles.length > 0
      ? '- Pass rule: every domain term of every request has 0 hits in requirement texts, domain labels and the earlier sets'
      : '- Pass rule: every domain term of every request has 0 hits in requirement texts and domain labels',
    '',
    avoidFiles.length > 0
      ? '| Request | Domain | Terms with hits (texts / labels / earlier sets) | Result |'
      : '| Request | Domain | Terms with hits (texts / labels) | Result |',
    '|---|---|---|---|',
  ]
  let failed = 0
  for (const request of requests) {
    const hits = request.terms
      .map((term) => {
        const pattern = termPattern(term)
        return {
          term,
          texts: lowerTexts.filter((t) => pattern.test(t)).length,
          labels: lowerDomains.filter((d) => pattern.test(d)).length,
          earlier: avoided.filter((t) => pattern.test(t)).length,
        }
      })
      .filter((hit) => hit.texts > 0 || hit.labels > 0 || hit.earlier > 0)
    if (hits.length > 0) failed++
    const counts = (h: (typeof hits)[number]) =>
      avoidFiles.length > 0 ? `${h.texts}/${h.labels}/${h.earlier}` : `${h.texts}/${h.labels}`
    lines.push(
      `| ${request.id} | ${request.domain} | ${hits.length === 0 ? `none of ${request.terms.length} terms` : hits.map((h) => `\`${h.term}\` ${counts(h)}`).join(', ')} | ${hits.length === 0 ? 'PASS' : 'FAIL'} |`,
    )
  }
  lines.push('', `Result: **${failed === 0 ? 'PASS' : `FAIL (${failed} requests)`}**`, '')
  lines.push('Terms per request:', '')
  for (const request of requests) lines.push(`- ${request.id}: ${request.terms.map((t) => `\`${t}\``).join(', ')}`)
  const report = lines.join('\n') + '\n'
  if (out) {
    await writeMarkdown(out, report)
    console.log(`Wrote ${relative(process.cwd(), out)}`)
  } else {
    process.stdout.write(report)
  }
  if (failed > 0) process.exitCode = 1
}

main().catch((error: unknown) => {
  console.error(error)
  process.exit(1)
})

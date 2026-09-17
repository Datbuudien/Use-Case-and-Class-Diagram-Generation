// The ONLY place that knows where the IR contract fixtures come from.
// Today: golden cases generated from the Python contract source (ml/schema, package uml_schema) by scripts/gen-golden.py.
// When the AI track publishes ml/schema/contract/, replace the body of loadContract() — tests stay unchanged.
import { createHash } from 'node:crypto'
import { existsSync, readdirSync, readFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import type { DiagramType, LintError } from '../../src'

export type Expectation = { code: string; pathContains: string }

export type DiagramCase = {
  kind: 'positive' | 'negative'
  name: string
  diagram: DiagramType
  input: unknown
  errors: LintError[]
  expect: Expectation | null
}

export type SampleLevelCase = { kind: 'sample-level'; name: string; expect: Expectation; reason: string }

export type Contract = {
  sourceDir: string
  datasetVersion: string | null
  counts: Record<'positive' | 'negative' | 'sample-level', number>
  diagramCases: DiagramCase[]
  sampleLevelCases: SampleLevelCase[]
  /** Empty when the fixtures still describe the contract source byte-for-byte. */
  integrityProblems: () => string[]
}

type Header = {
  kind: 'header'
  datasetVersion: string | null
  sourceDir: string
  source: { combined: string; files: Record<string, string>; freezeManifest: string | null }
  counts: Contract['counts']
}

type RawCase =
  (Omit<DiagramCase, 'input'> & { input?: unknown; inputRef?: { file: string; key: DiagramType } }) | SampleLevelCase

const HASHED_SOURCES = ['uml_schema/models.py', 'uml_schema/lint.py', 'tests/test_samples.py', 'samples_src.py']
/** Canonical samples and dataset manifests, relative to the contract source directory. */
export const SAMPLES_SUBDIR = 'samples'
export const REPO_ROOT = fileURLToPath(new URL('../../../../../', import.meta.url))
const GOLDEN_FILE = fileURLToPath(new URL('../golden/lint-cases.jsonl', import.meta.url))

const normalizedSha256 = (file: string) =>
  createHash('sha256').update(readFileSync(file, 'utf8').replace(/\r\n/g, '\n'), 'utf8').digest('hex')

export const contractSourceDir = (): string => process.env.UML_IR_SOURCE_DIR ?? path.join(REPO_ROOT, 'ml', 'schema')

const fingerprint = (dir: string) => {
  const samples = readdirSync(path.join(dir, SAMPLES_SUBDIR))
    .filter((name) => /^sample_.*\.json$/.test(name))
    .map((name) => `${SAMPLES_SUBDIR}/${name}`)
  const names = [...HASHED_SOURCES, ...samples].sort()
  const files = Object.fromEntries(names.map((name) => [name, normalizedSha256(path.join(dir, name))]))
  const combined = createHash('sha256')
    .update(names.map((name) => `${name}\0${files[name]}\n`).join(''), 'utf8')
    .digest('hex')
  const freezeFile = path.join(dir, SAMPLES_SUBDIR, 'freeze_manifest.json')
  return { combined, files, freezeManifest: existsSync(freezeFile) ? normalizedSha256(freezeFile) : null }
}

export function loadContract(): Contract {
  const publishedContract = path.join(REPO_ROOT, 'ml', 'schema', 'contract')
  if (existsSync(publishedContract)) {
    throw new Error(
      `${publishedContract} exists: switch loadContract() to the published contract fixtures ` +
        'and retire scripts/gen-golden.py.',
    )
  }

  const lines = readFileSync(GOLDEN_FILE, 'utf8').split('\n').filter(Boolean)
  const [headerLine, ...caseLines] = lines
  if (!headerLine) throw new Error(`${GOLDEN_FILE} is empty — run npm run gen:golden`)
  const header = JSON.parse(headerLine) as Header
  const sourceDir = contractSourceDir()
  const raw = caseLines.map((line) => JSON.parse(line) as RawCase)

  const diagramCases: DiagramCase[] = []
  const sampleLevelCases: SampleLevelCase[] = []
  for (const entry of raw) {
    if (entry.kind === 'sample-level') {
      sampleLevelCases.push(entry)
      continue
    }
    const { inputRef, ...rest } = entry
    const input = inputRef
      ? (JSON.parse(readFileSync(path.join(sourceDir, inputRef.file), 'utf8')) as Record<string, unknown>)[inputRef.key]
      : entry.input
    diagramCases.push({ ...rest, input })
  }

  const integrityProblems = () => {
    const current = fingerprint(sourceDir)
    const problems: string[] = []
    const allNames = new Set([...Object.keys(header.source.files), ...Object.keys(current.files)])
    for (const name of [...allNames].sort()) {
      if (header.source.files[name] !== current.files[name])
        problems.push(`${name} changed since fixtures were generated`)
    }
    if (header.source.freezeManifest !== current.freezeManifest) problems.push('freeze_manifest.json changed')
    if (problems.length > 0) {
      problems.push('regenerate with `npm run gen:golden`, review the lint diff and update the TypeScript port')
    }
    return problems
  }

  return {
    sourceDir: path.relative(REPO_ROOT, sourceDir).split(path.sep).join('/'),
    datasetVersion: header.datasetVersion,
    counts: header.counts,
    diagramCases,
    sampleLevelCases,
    integrityProblems,
  }
}

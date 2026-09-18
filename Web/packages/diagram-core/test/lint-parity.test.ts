import { describe, expect, it } from 'vitest'
import { lintDiagram, type LintError } from '../src'
import { loadContract, loadSupplement, type DiagramCase } from './contract/source'

const contract = loadContract()
const supplement = loadSupplement()

/**
 * Every rule this package ports from the Python linter. The fixtures of both sources together have to reach all of
 * them: the published contract alone exercises about half, and losing the supplement would let the other half drift
 * without a single test turning red. `size-mismatch` is deliberately absent — it judges dataset metadata, which the
 * editor does not carry.
 */
const PORTED_CODES = [
  'schema',
  'dup-id',
  'dup-name',
  'missing-endpoint',
  'self-relation',
  'dup-relation',
  'assoc-endpoints',
  'uc-only',
  'extend-condition',
  'condition-misuse',
  'generalization-kind',
  'orphan-usecase',
  'cycle',
  'missing-target',
  'enum-shape',
  'enum-abstract',
  'dup-literal',
  'naming',
  'literals-misuse',
  'interface-shape',
  'dup-member',
  'unknown-type',
  'static-default',
  'default-misuse',
  'derived-undefined',
  'enum-dependency',
  'multiplicity-required',
  'composition-whole',
  'enum-relation',
  'multiplicity-forbidden',
  'realization-target',
  'realization-source',
  'inheritance-kind',
  'multi-edge-label',
]

const nonSchemaKeys = (errors: LintError[]) =>
  errors
    .filter((error) => error.code !== 'schema')
    .map((error) => `${error.code} @ ${error.path}`)
    .sort()
const hasSchemaError = (errors: LintError[]) => errors.some((error) => error.code === 'schema')

const checkAgainstPython = (testCase: DiagramCase) => {
  const actual = lintDiagram(testCase.diagram, testCase.input)

  expect(hasSchemaError(actual)).toBe(hasSchemaError(testCase.errors))
  expect(nonSchemaKeys(actual)).toEqual(nonSchemaKeys(testCase.errors))
  if (testCase.expect) {
    const { code, pathContains } = testCase.expect
    expect(actual.some((error) => error.code === code && error.path.includes(pathContains))).toBe(true)
  }
}

describe(`lint parity with the published IR contract (${contract.sourceDir}, ${contract.datasetVersion})`, () => {
  it('the published contract is intact and speaks the schema version this package ports', () => {
    expect(contract.integrityProblems()).toEqual([])
    expect(contract.schemaVersion).toBe('1.2')
  })

  it('covers both diagrams of every sample and every reviewed mutation', () => {
    for (const kind of ['positive', 'negative'] as const) {
      expect(contract.diagramCases.filter((testCase) => testCase.kind === kind)).toHaveLength(contract.counts[kind])
    }
    expect(contract.counts.positive).toBeGreaterThanOrEqual(22)
    expect(contract.counts.negative).toBeGreaterThan(0)
  })

  it.each(contract.diagramCases)('$kind $name', checkAgainstPython)

  /**
   * A mutation is applied to a whole sample, so only one of its two diagrams usually shows the damage. The contract
   * publishes both, and the untouched one has to come out clean — if it did not, the mutation would be changing more
   * than it claims and the case above would be proving nothing.
   */
  it('leaves the diagram a mutation does not touch without any error', () => {
    const untouched = contract.diagramCases.filter(
      (testCase) => testCase.kind === 'negative' && !testCase.expectAppliesToDiagram,
    )

    expect(untouched).not.toHaveLength(0)
    for (const testCase of untouched) {
      expect(testCase.expect, testCase.name).toBeNull()
      expect(testCase.errors, testCase.name).toEqual([])
      expect(lintDiagram(testCase.diagram, testCase.input), testCase.name).toEqual([])
    }
  })
})

describe(`lint parity with the supplementary mutations (${supplement.sourceFile})`, () => {
  it('was generated from the Python sources as they are now', () => {
    expect(supplement.integrityProblems()).toEqual([])
  })

  it.each(supplement.diagramCases)('$kind $name', checkAgainstPython)

  it('only calls a mutation sample-level when it cannot belong to a diagram', () => {
    for (const testCase of supplement.sampleLevelCases) {
      expect(testCase.reason).not.toBe('')
      expect(testCase.expect.pathContains.startsWith('usecase.')).toBe(false)
      expect(testCase.expect.pathContains.startsWith('class.')).toBe(false)
    }
  })
})

describe('rule coverage', () => {
  it('reaches every rule this package ports, across both sources', () => {
    const seen = new Set(
      [...contract.diagramCases, ...supplement.diagramCases].flatMap((testCase) =>
        testCase.errors.map((error) => error.code),
      ),
    )
    for (const testCase of supplement.sampleLevelCases) seen.add(testCase.expect.code)

    expect([...PORTED_CODES].filter((code) => !seen.has(code))).toEqual([])
  })
})

import { describe, expect, it } from 'vitest'
import { lintDiagram, type LintError } from '../src'
import { loadContract } from './contract/source'

const contract = loadContract()

const nonSchemaKeys = (errors: LintError[]) =>
  errors
    .filter((error) => error.code !== 'schema')
    .map((error) => `${error.code} @ ${error.path}`)
    .sort()
const hasSchemaError = (errors: LintError[]) => errors.some((error) => error.code === 'schema')

describe(`lint parity with the IR contract source (${contract.sourceDir}, ${contract.datasetVersion})`, () => {
  it('fixtures were generated from the current contract source', () => {
    expect(contract.integrityProblems()).toEqual([])
  })

  it('covers both diagrams of every golden sample and every mutation', () => {
    expect(contract.counts.positive).toBe(contract.diagramCases.filter((c) => c.kind === 'positive').length)
    expect(contract.counts.positive).toBeGreaterThanOrEqual(22)
    expect(contract.counts.negative).toBeGreaterThan(0)
  })

  it.each(contract.diagramCases)('$kind $name', (testCase) => {
    const actual = lintDiagram(testCase.diagram, testCase.input)

    expect(hasSchemaError(actual)).toBe(hasSchemaError(testCase.errors))
    expect(nonSchemaKeys(actual)).toEqual(nonSchemaKeys(testCase.errors))
    if (testCase.expect) {
      const { code, pathContains } = testCase.expect
      expect(actual.some((error) => error.code === code && error.path.includes(pathContains))).toBe(true)
    }
  })

  it('only classifies mutations as sample-level when they cannot belong to a diagram', () => {
    for (const testCase of contract.sampleLevelCases) {
      expect(testCase.reason).not.toBe('')
      expect(testCase.expect.pathContains.startsWith('usecase.')).toBe(false)
      expect(testCase.expect.pathContains.startsWith('class.')).toBe(false)
    }
  })
})

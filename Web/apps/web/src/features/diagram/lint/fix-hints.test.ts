import { lintDiagram, type LintError } from '@uml/diagram-core'
import { describe, expect, it } from 'vitest'
import { messages } from '@/messages/vi'
import { fixHintFor } from './fix-hints'

/**
 * Every rule `packages/diagram-core` ports from the Python linter — the same list its `lint-parity` test guards,
 * kept here so a rule that gains a code without gaining advice turns this test red. `size-mismatch` is absent on
 * purpose: it judges dataset metadata, which the editor does not carry.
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
] as const

const error = (code: string, path = 'class.classes[c1]', message = ''): LintError => ({ code, path, message })

const classifier = (id: string, name: string, extra: Record<string, unknown> = {}) => ({
  id,
  name,
  kind: 'class',
  isAbstract: false,
  attributes: [],
  methods: [],
  ...extra,
})

const classDiagram = (classes: unknown[], relations: unknown[] = [], constraints: unknown[] = []) => ({
  schemaVersion: '1.2',
  classes,
  relations,
  constraints,
})

/** The lint errors a diagram really produces, so a hint is chosen from a message the linter actually writes. */
const lintOf = (input: unknown): LintError[] => lintDiagram('class', input)

const findError = (errors: LintError[], code: string, inMessage: string) => {
  const found = errors.find((candidate) => candidate.code === code && candidate.message.includes(inMessage))
  if (!found) throw new Error(`no ${code} error mentioning "${inMessage}" in ${JSON.stringify(errors)}`)
  return found
}

describe('fixHintFor', () => {
  it('has advice for every rule the linter of this project can report', () => {
    const missing = PORTED_CODES.filter((code) => fixHintFor(error(code)) === null)
    expect(missing).toEqual([])
  })

  it('gives each rule its own sentence', () => {
    const hints = PORTED_CODES.map((code) => fixHintFor(error(code)))
    expect(new Set(hints).size).toBe(PORTED_CODES.length)
    for (const hint of hints) expect(hint?.length).toBeGreaterThan(20)
  })

  it('says nothing for a rule this build does not know, rather than guessing', () => {
    expect(fixHintFor(error('size-mismatch'))).toBeNull()
    expect(fixHintFor(error('a-rule-added-later'))).toBeNull()
  })

  it('tells the three naming checks apart by the message the linter wrote', () => {
    const errors = lintOf(
      classDiagram([
        { ...classifier('c1', 'Status', { kind: 'enum' }), literals: ['ok'] },
        classifier('c2', 'Loan', {
          attributes: [
            { name: 'maxDays', type: 'int', visibility: 'public', isStatic: true, defaultValue: '30' },
            { name: 'DueDate', type: 'Date', visibility: 'private' },
          ],
        }),
      ]),
    )

    expect(fixHintFor(findError(errors, 'naming', 'literal'))).toBe(messages.lint.hints.namingLiteral)
    expect(fixHintFor(findError(errors, 'naming', 'static attribute'))).toBe(messages.lint.hints.namingStatic)
    expect(fixHintFor(findError(errors, 'naming', 'attribute must be camelCase'))).toBe(
      messages.lint.hints.namingAttribute,
    )
  })

  it('fixes enum-dependency at the end the error is about', () => {
    const attributeSide = lintOf(
      classDiagram([
        classifier('c1', 'Loan', { attributes: [{ name: 'status', type: 'Status', visibility: 'private' }] }),
        { ...classifier('c2', 'Status', { kind: 'enum' }), literals: ['OPEN'] },
      ]),
    )
    const relationSide = lintOf(
      classDiagram(
        [classifier('c1', 'Loan'), { ...classifier('c2', 'Status', { kind: 'enum' }), literals: ['OPEN'] }],
        [{ id: 'e1', type: 'dependency', from: 'c1', to: 'c2' }],
      ),
    )

    const fromAttribute = findError(attributeSide, 'enum-dependency', 'enum attribute')
    expect(fromAttribute.path).toContain('.attributes[')
    expect(fixHintFor(fromAttribute)).toBe(messages.lint.hints.enumDependencyAttribute)

    const fromRelation = findError(relationSide, 'enum-dependency', 'backed by an attribute')
    expect(fromRelation.path).toBe('class.relations[e1]')
    expect(fixHintFor(fromRelation)).toBe(messages.lint.hints.enumDependencyRelation)
  })

  it('advises on the errors an empty new element produces in the editor', () => {
    const errors = lintOf(classDiagram([{ ...classifier('c1', 'Status', { kind: 'enum' }), literals: [] }]))
    expect(errors.map((one) => one.code)).toContain('enum-shape')
    for (const one of errors) expect(fixHintFor(one)).not.toBeNull()
  })
})

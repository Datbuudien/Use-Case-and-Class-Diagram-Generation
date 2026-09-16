// Every RELATION_RULES entry must agree with lint on generated two-node diagrams.
import { describe, expect, it } from 'vitest'
import {
  allowedRelationTypes,
  CLASS_RELATION_TYPES,
  USECASE_RELATION_TYPES,
  isEndpointPairAllowed,
  lintClass,
  lintUseCase,
  relationRule,
  type EndpointKind,
  type LintError,
} from '../src'

const ENDPOINT_CODES = new Set([
  'assoc-endpoints',
  'uc-only',
  'generalization-kind',
  'enum-relation',
  'realization-target',
  'realization-source',
  'inheritance-kind',
  'enum-dependency',
])

const endpointErrors = (errors: LintError[]) => errors.filter((error) => ENDPOINT_CODES.has(error.code))

const useCaseNode = (kind: EndpointKind, id: string) =>
  kind === 'actor'
    ? { collection: 'actors', value: { id: `a${id}`, name: `Actor ${id}`, kind: 'primary' } }
    : { collection: 'useCases', value: { id: `uc${id}`, name: `Use case ${id}`, description: 'Does something.' } }

const useCaseDiagram = (type: string, from: EndpointKind, to: EndpointKind) => {
  const source = useCaseNode(from, '1')
  const target = useCaseNode(to, '2')
  const rule = relationRule('usecase', type)
  const nodes = { actors: [] as unknown[], useCases: [] as unknown[] }
  for (const node of [source, target]) nodes[node.collection as 'actors' | 'useCases'].push(node.value)
  return {
    schemaVersion: '1.2',
    system: { name: 'System' },
    ...nodes,
    relations: [
      {
        id: 'r1',
        type,
        from: source.value.id,
        to: target.value.id,
        ...(rule?.condition === 'required' ? { condition: 'when needed' } : {}),
      },
    ],
    constraints: [],
  }
}

const classifier = (kind: EndpointKind, id: string, extraAttributes: unknown[] = []) => {
  if (kind === 'enum')
    return { id, name: `Enum${id}`, kind, isAbstract: false, attributes: [], methods: [], literals: ['A'] }
  if (kind === 'interface') return { id, name: `Iface${id}`, kind, isAbstract: true, attributes: [], methods: [] }
  return { id, name: `Class${id}`, kind: 'class', isAbstract: false, attributes: extraAttributes, methods: [] }
}

const classDiagram = (type: string, from: EndpointKind, to: EndpointKind, withMultiplicity: boolean) => {
  const rule = relationRule('class', type)
  const backing =
    type === 'dependency' && to === 'enum' && from === 'class'
      ? [{ name: 'status', type: 'Enumc2', visibility: 'private' }]
      : []
  return {
    schemaVersion: '1.2',
    classes: [classifier(from, 'c1', backing), classifier(to, 'c2')],
    relations: [
      {
        id: 'e1',
        type,
        from: 'c1',
        to: 'c2',
        ...(withMultiplicity ? { fromMultiplicity: '1', toMultiplicity: '0..*' } : {}),
        ...(rule?.labelByConvention ? { label: 'items' } : {}),
      },
    ],
    constraints: [],
  }
}

describe('RELATION_RULES agree with lint', () => {
  const useCaseKinds: EndpointKind[] = ['actor', 'usecase']
  const classKinds: EndpointKind[] = ['class', 'interface', 'enum']

  for (const type of USECASE_RELATION_TYPES) {
    for (const from of useCaseKinds) {
      for (const to of useCaseKinds) {
        const allowed = isEndpointPairAllowed('usecase', type, from, to)
        it(`usecase ${type} ${from} -> ${to}: allowed=${allowed}`, () => {
          const errors = lintUseCase(useCaseDiagram(type, from, to)).filter((e) => e.code !== 'orphan-usecase')
          if (allowed) expect(errors).toEqual([])
          else expect(endpointErrors(errors).length).toBeGreaterThan(0)
        })
      }
    }
  }

  for (const type of CLASS_RELATION_TYPES) {
    const rule = relationRule('class', type)
    for (const from of classKinds) {
      for (const to of classKinds) {
        const allowed = isEndpointPairAllowed('class', type, from, to)
        it(`class ${type} ${from} -> ${to}: allowed=${allowed}`, () => {
          const errors = lintClass(classDiagram(type, from, to, rule?.multiplicity === 'required'))
          if (allowed) expect(errors).toEqual([])
          else expect(endpointErrors(errors).length).toBeGreaterThan(0)
        })
      }
    }
  }

  it.each(CLASS_RELATION_TYPES.map((type) => [type]))('%s multiplicity rule matches lint', (type) => {
    const rule = relationRule('class', type)
    const [from, to] = rule?.endpoints[0] ?? ['class', 'class']
    if (rule?.multiplicity === 'required') {
      expect(lintClass(classDiagram(type, from, to, false)).map((e) => e.code)).toContain('multiplicity-required')
    } else {
      expect(lintClass(classDiagram(type, from, to, true)).map((e) => e.code)).toContain('multiplicity-forbidden')
    }
  })

  it('composition whole side accepts exactly the declared multiplicities', () => {
    const whole = relationRule('class', 'composition')?.wholeMultiplicity ?? []
    for (const value of ['1', '0..1', '0..*', '1..*', '*']) {
      const diagram = classDiagram('composition', 'class', 'class', true)
      diagram.relations[0] = { ...diagram.relations[0]!, fromMultiplicity: value } as (typeof diagram.relations)[0]
      const hasError = lintClass(diagram).some((e) => e.code === 'composition-whole')
      expect(hasError).toBe(!whole.includes(value))
    }
  })

  it('lists the relation types an edge context menu may offer for a pair of endpoints', () => {
    expect(allowedRelationTypes('usecase', 'actor', 'usecase')).toEqual(['association'])
    expect(allowedRelationTypes('usecase', 'usecase', 'usecase')).toEqual(['include', 'extend', 'generalization'])
    expect(allowedRelationTypes('class', 'class', 'interface')).toEqual([
      'association',
      'aggregation',
      'composition',
      'realization',
      'dependency',
    ])
    expect(allowedRelationTypes('class', 'enum', 'enum')).toEqual([])
    expect(relationRule('class', 'no-such-type')).toBeUndefined()
    expect(isEndpointPairAllowed('class', 'no-such-type', 'class', 'class')).toBe(false)
  })

  it('extend requires a condition and other use case relations forbid it', () => {
    const extend = useCaseDiagram('extend', 'usecase', 'usecase')
    extend.relations[0] = { ...extend.relations[0]!, condition: '  ' } as (typeof extend.relations)[0]
    expect(lintUseCase(extend).map((e) => e.code)).toContain('extend-condition')

    const include = useCaseDiagram('include', 'usecase', 'usecase')
    include.relations[0] = { ...include.relations[0]!, condition: 'x' } as (typeof include.relations)[0]
    expect(lintUseCase(include).map((e) => e.code)).toContain('condition-misuse')
  })
})

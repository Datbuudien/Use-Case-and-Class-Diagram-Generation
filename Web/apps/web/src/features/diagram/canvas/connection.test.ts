import {
  addActor,
  addClassifier,
  addUseCase,
  allowedRelationTypes,
  createDiagram,
  readDiagramSnapshot,
  RELATION_RULES,
  type EndpointKind,
  type RelationType,
} from '@uml/diagram-core'
import { describe, expect, it } from 'vitest'
import * as Y from 'yjs'
import { connectNodes, planConnection } from './connection'

function useCaseDoc() {
  const doc = new Y.Doc()
  const id = createDiagram(doc, { type: 'usecase', name: 'UC' })
  const system = readDiagramSnapshot(doc, id).nodes[0]!.key
  const keys: Record<string, [string, string]> = {
    actor: [addActor(doc, id), addActor(doc, id)],
    usecase: [addUseCase(doc, id), addUseCase(doc, id)],
  }
  return { doc, id, system, keys }
}

function classDoc() {
  const doc = new Y.Doc()
  const id = createDiagram(doc, { type: 'class', name: 'C' })
  const keys: Record<string, [string, string]> = {
    class: [addClassifier(doc, id), addClassifier(doc, id)],
    interface: [addClassifier(doc, id, { kind: 'interface' }), addClassifier(doc, id, { kind: 'interface' })],
    enum: [addClassifier(doc, id, { kind: 'enum' }), addClassifier(doc, id, { kind: 'enum' })],
  }
  return { doc, id, keys }
}

const legal = (diagram: 'usecase' | 'class', from: EndpointKind, to: EndpointKind): RelationType[] =>
  [
    ...new Set([...allowedRelationTypes(diagram, from, to), ...allowedRelationTypes(diagram, to, from)]),
  ] as RelationType[]

describe('allowed connections per endpoint pair (RELATION_RULES)', () => {
  const cases = [
    { diagram: 'usecase' as const, kinds: ['actor', 'usecase'] as const, make: useCaseDoc },
    { diagram: 'class' as const, kinds: ['class', 'interface', 'enum'] as const, make: classDoc },
  ]
  for (const { diagram, kinds, make } of cases) {
    for (const from of kinds) {
      for (const to of kinds) {
        it(`${diagram}: ${from} → ${to}`, () => {
          const { doc, id, keys } = make()
          const source = keys[from]![0]
          const target = keys[to]![1]
          const types = legal(diagram, from, to)
          const auto = planConnection(doc, id, source, target, 'auto')
          expect(auto.ok).toBe(types.length > 0)
          for (const rule of RELATION_RULES.filter((candidate) => candidate.diagram === diagram)) {
            const plan = planConnection(doc, id, source, target, rule.type)
            expect(plan, `${rule.type}`).toEqual(
              types.includes(rule.type)
                ? { ok: true, type: rule.type }
                : // A pair with no legal relation at all is refused whatever the tool.
                  { ok: false, reason: types.length === 0 ? 'not-allowed' : 'tool-not-allowed' },
            )
          }
        })
      }
    }
  }

  it('refuses self-connections, the system boundary and unknown nodes', () => {
    const { doc, id, system, keys } = useCaseDoc()
    const actor = keys.actor![0]
    expect(planConnection(doc, id, actor, actor, 'auto')).toEqual({ ok: false, reason: 'self' })
    expect(planConnection(doc, id, system, actor, 'auto')).toEqual({ ok: false, reason: 'not-allowed' })
    expect(planConnection(doc, id, actor, 'ghost', 'auto')).toEqual({ ok: false, reason: 'not-allowed' })
    expect(planConnection(doc, id, null, actor, 'auto')).toEqual({ ok: false, reason: 'not-allowed' })
    expect(planConnection(doc, id, keys.actor![0], keys.actor![1], 'association')).toEqual({
      ok: false,
      reason: 'tool-not-allowed',
    })
  })
})

describe('connectNodes', () => {
  it('stores a use-case association actor → use case whatever the drag direction', () => {
    const { doc, id, keys } = useCaseDoc()
    const actor = keys.actor![0]
    const useCase = keys.usecase![0]
    const outcome = connectNodes(doc, id, useCase, actor, 'auto')
    expect(outcome.status).toBe('created')
    expect(readDiagramSnapshot(doc, id).edges[0]).toMatchObject({ type: 'association', from: actor, to: useCase })
  })

  it('asks for a condition before creating an extend relation', () => {
    const { doc, id, keys } = useCaseDoc()
    expect(connectNodes(doc, id, keys.usecase![0], keys.usecase![1], 'extend')).toEqual({ status: 'needs-condition' })
    expect(readDiagramSnapshot(doc, id).edges).toEqual([])
  })

  it('does not write anything for an illegal pair', () => {
    const { doc, id, keys } = classDoc()
    const outcome = connectNodes(doc, id, keys.enum![0], keys.interface![0], 'inheritance')
    expect(outcome).toEqual({ status: 'rejected', plan: { ok: false, reason: 'tool-not-allowed' } })
    expect(readDiagramSnapshot(doc, id).edges).toEqual([])
  })
})

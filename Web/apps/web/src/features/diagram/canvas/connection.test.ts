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
import { connectNodes, dropAnchors, nodeUnder, planConnection, type DropCandidate } from './connection'
import { SIDE_ANCHORS } from './geometry'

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

describe('drawing a relation by hand', () => {
  const book: DropCandidate = { key: 'book', box: { x: 0, y: 0, w: 100, h: 50 }, outline: 'rect' }
  const shelf: DropCandidate = { key: 'shelf', box: { x: 60, y: 20, w: 100, h: 50 }, outline: 'rect' }

  it('lands on the top-most node under the pointer, a little outside it included, never on its own node', () => {
    expect(nodeUnder([book, shelf], { x: 80, y: 30 }, 'none')?.key).toBe('shelf')
    expect(nodeUnder([book, shelf], { x: 80, y: 30 }, 'shelf')?.key).toBe('book')
    expect(nodeUnder([book, shelf], { x: -6, y: 10 }, 'shelf')?.key).toBe('book')
    expect(nodeUnder([book, shelf], { x: 500, y: 500 }, 'none')).toBeUndefined()
  })

  it('pins the start on its handle side and the end where it was dropped near the outline', () => {
    expect(dropAnchors('bottom', book, { x: 100, y: 25 })).toEqual({
      fromAnchor: SIDE_ANCHORS.bottom,
      toAnchor: SIDE_ANCHORS.right,
    })
  })

  it('leaves the end floating for a drop deep inside the node', () => {
    expect(dropAnchors('top', book, { x: 55, y: 27 })).toEqual({ fromAnchor: SIDE_ANCHORS.top })
    expect(dropAnchors(null, book, { x: 50, y: 25 })).toEqual({})
  })

  it('creates the relation with both anchors on the nodes they were chosen on', () => {
    const { doc, id, keys } = useCaseDoc()
    const actor = keys.actor![0]
    const useCase = keys.usecase![0]
    // Drawn from the use case: the stored association still goes actor → use case, each anchor stays on its node.
    const outcome = connectNodes(doc, id, useCase, actor, 'auto', { fromAnchor: 0.375, toAnchor: 0.875 })
    expect(outcome.status).toBe('created')
    const created = outcome.status === 'created' ? outcome.edgeKey : ''
    expect(readDiagramSnapshot(doc, id).anchors[created]).toEqual({ from: 0.875, to: 0.375 })
  })
})

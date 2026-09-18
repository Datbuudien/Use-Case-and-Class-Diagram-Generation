import { describe, expect, it } from 'vitest'
import { decorateEdges, decorateNodes, NO_DECORATION, type Decoration } from './decorate'
import type { UmlFlowEdge, UmlFlowNode } from './flow-types'

const node = (id: string): UmlFlowNode => ({
  id,
  position: { x: 0, y: 0 },
  type: 'usecase',
  data: { name: id, description: '' },
})

const edge = (id: string): UmlFlowEdge => ({
  id,
  source: 'n1',
  target: 'n2',
  type: 'uml',
  data: { diagram: 'class', relation: 'association', offset: 0 },
})

const decoration = (values: Partial<Decoration>): Decoration => ({ ...NO_DECORATION, ...values })

describe('decorateNodes', () => {
  it('returns the same list when nobody is pointing at anything', () => {
    const nodes = [node('n1')]
    expect(decorateNodes(nodes, NO_DECORATION)).toBe(nodes)
  })

  it('outlines a node in the colour of the peer who selected it', () => {
    const decorated = decorateNodes(
      [node('n1'), node('n2')],
      decoration({ peerSelection: new Map([['n1', 'oklch(0.6 0.2 100)']]) }),
    )
    expect(decorated[0]).toMatchObject({
      className: 'uml-peer-selected',
      style: { '--uml-peer-color': 'oklch(0.6 0.2 100)' },
    })
    expect(decorated[1]!.className).toBeUndefined()
  })

  it('marks what the AI wrote, and both marks at once', () => {
    const decorated = decorateNodes(
      [node('n1'), node('n2')],
      decoration({ peerSelection: new Map([['n1', 'red']]), aiTouched: new Set(['n1', 'n2']) }),
    )
    expect(decorated[0]!.className).toBe('uml-peer-selected uml-ai-touched')
    expect(decorated[1]!.className).toBe('uml-ai-touched')
    expect(decorated[1]!.style).toBeUndefined()
  })

  it('does not touch the nodes it leaves alone', () => {
    const untouched = node('n2')
    const decorated = decorateNodes([node('n1'), untouched], decoration({ aiTouched: new Set(['n1']) }))
    expect(decorated[1]).toBe(untouched)
  })
})

describe('decorateEdges', () => {
  it('passes the marks through data, which is what UmlEdge reads', () => {
    const decorated = decorateEdges(
      [edge('e1'), edge('e2')],
      decoration({ peerSelection: new Map([['e1', 'blue']]), aiTouched: new Set(['e2']) }),
    )
    expect(decorated[0]!.data).toMatchObject({ relation: 'association', peerColor: 'blue', aiTouched: false })
    expect(decorated[1]!.data).toMatchObject({ peerColor: undefined, aiTouched: true })
  })

  it('returns the same list when there is nothing to mark', () => {
    const edges = [edge('e1')]
    expect(decorateEdges(edges, NO_DECORATION)).toBe(edges)
    expect(decorateEdges(edges, decoration({ aiTouched: new Set(['other']) }))[0]).toBe(edges[0])
  })
})

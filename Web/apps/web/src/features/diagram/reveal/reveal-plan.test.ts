import { describe, expect, it } from 'vitest'
import type { UmlFlowEdge, UmlFlowNode } from '../canvas/flow-types'
import { arrangeMs, dropStepMs, MOVE_MS, pileSpot, stageEdges, stageNodes, type RevealView } from './reveal-plan'

const node = (id: string, type: 'actor' | 'system' = 'actor'): UmlFlowNode =>
  (type === 'system'
    ? { id, type, position: { x: 500, y: 500 }, data: { name: id } }
    : {
        id,
        type,
        position: { x: 500, y: 500 },
        measured: { width: 100, height: 60 },
        data: { name: id, kind: 'primary' },
      }) as UmlFlowNode

const edge: UmlFlowEdge = {
  id: 'e1',
  source: 'a',
  target: 'b',
  type: 'uml',
  data: { diagram: 'usecase', relation: 'association', offset: 0 },
}

const view = (values: Partial<RevealView>): RevealView => ({
  phase: 'dropping',
  order: ['a', 'b', 'c'],
  shown: 0,
  center: { x: 0, y: 0 },
  ...values,
})

const nodes = [node('a'), node('b'), node('c'), node('s', 'system')]

describe('stageNodes', () => {
  it('leaves the canvas alone when nothing is staged', () => {
    expect(stageNodes(nodes, null)).toBe(nodes)
  })

  it('piles the dropped elements around the middle and keeps the rest waiting, still measurable', () => {
    const staged = stageNodes(nodes, view({ shown: 2 }))
    const [a, b, c, system] = staged
    expect(a!.className).toBe('uml-reveal-dropped')
    expect(b!.className).toBe('uml-reveal-dropped')
    expect(c!.className).toBe('uml-reveal-waiting')
    expect(c!.hidden).toBeUndefined()
    // Centred on its measured size, then nudged off the middle like a thrown card.
    expect(a!.position).toEqual({ x: -50 + pileSpot(0).dx, y: -30 + pileSpot(0).dy })
    expect(b!.zIndex).toBeGreaterThan(a!.zIndex!)
    expect(a).toMatchObject({ draggable: false, selectable: false })
    expect(system!.hidden).toBe(true)
  })

  it('sends the elements to their own places one after another', () => {
    const staged = stageNodes(nodes, view({ phase: 'arranging', shown: 3 }))
    expect(staged[0]!.position).toEqual({ x: 500, y: 500 })
    expect(staged.slice(0, 3).map((item) => item.className)).toEqual(Array(3).fill('uml-reveal-arranging'))
    const delays = staged.slice(0, 3).map((item) => (item.style as Record<string, string>)['--uml-reveal-delay'])
    expect(delays[0]).toBe('0ms')
    expect(Number.parseInt(delays[2]!, 10)).toBeGreaterThan(Number.parseInt(delays[1]!, 10))
  })

  it('brings the boundary back once everything has landed', () => {
    const staged = stageNodes(nodes, view({ phase: 'settling', shown: 3 }))
    expect(staged[3]).toMatchObject({ className: 'uml-reveal-fade' })
    expect(staged[3]!.hidden).toBeUndefined()
    expect(staged[0]).toBe(nodes[0])
  })
})

describe('stageEdges', () => {
  it('hides relations until the elements have landed, then draws them', () => {
    expect(stageEdges([edge], null)[0]).toBe(edge)
    expect(stageEdges([edge], view({ phase: 'stacked' }))[0]!.hidden).toBe(true)
    expect(stageEdges([edge], view({ phase: 'arranging' }))[0]!.hidden).toBe(true)
    expect(stageEdges([edge], view({ phase: 'settling' }))[0]).toMatchObject({ className: 'uml-reveal-edge' })
  })
})

describe('timing', () => {
  it('builds a small pile at a readable pace and a large one within a few seconds', () => {
    expect(dropStepMs(3)).toBe(170)
    expect(dropStepMs(40) * 40).toBeLessThanOrEqual(3_000)
    expect(arrangeMs(1)).toBe(MOVE_MS)
    expect(arrangeMs(40)).toBeLessThan(3_000)
  })

  it('places the same element on the same spot every time', () => {
    expect(pileSpot(7)).toEqual(pileSpot(7))
    expect(Math.abs(pileSpot(7).tilt)).toBeLessThanOrEqual(6)
  })
})

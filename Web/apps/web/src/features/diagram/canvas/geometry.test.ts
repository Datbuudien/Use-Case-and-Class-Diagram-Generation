import { describe, expect, it } from 'vitest'
import { boundaryBox, edgeGeometry, endLabelPoint, outlinePoint, parallelOffset, PARALLEL_GAP } from './geometry'

const box = { x: 0, y: 0, w: 100, h: 50 }

describe('outline intersection', () => {
  it('meets the rectangle border towards the target', () => {
    expect(outlinePoint(box, 'rect', { x: 500, y: 25 })).toEqual({ x: 100, y: 25 })
    expect(outlinePoint(box, 'rect', { x: 50, y: -300 })).toEqual({ x: 50, y: 0 })
    expect(outlinePoint(box, 'rect', { x: 50, y: 25 })).toEqual({ x: 50, y: 25 })
  })

  it('meets the ellipse border, inside the bounding box corner', () => {
    const point = outlinePoint(box, 'ellipse', { x: 150, y: 75 })
    const onEllipse = ((point.x - 50) / 50) ** 2 + ((point.y - 25) / 25) ** 2
    expect(onEllipse).toBeCloseTo(1)
    expect(point.x).toBeLessThan(100)
  })
})

describe('edge geometry', () => {
  const left = { box: { x: 0, y: 0, w: 100, h: 50 }, outline: 'rect' as const }
  const right = { box: { x: 300, y: 0, w: 100, h: 50 }, outline: 'rect' as const }

  it('draws a straight line between outlines when the edge is alone', () => {
    const geometry = edgeGeometry(left, right, 0)
    expect(geometry.path).toBe('M 100,25 L 300,25')
    expect(geometry.label).toEqual({ x: 200, y: 25 })
  })

  it('bends parallel edges to opposite sides by the gap', () => {
    const above = edgeGeometry(left, right, -0.5)
    const below = edgeGeometry(left, right, 0.5)
    expect(above.path).toContain(' Q ')
    // Endpoints slide along the outlines, so the visible gap is at least PARALLEL_GAP, not exactly it.
    expect(above.label.y).toBeLessThan(25)
    expect(below.label.y).toBeGreaterThan(25)
    expect(below.label.y - above.label.y).toBeGreaterThanOrEqual(PARALLEL_GAP)
  })

  it('offsets end labels along and beside the edge', () => {
    expect(endLabelPoint({ x: 0, y: 0 }, { x: 100, y: 0 })).toEqual({ x: 18, y: 10 })
  })

  it('spreads offsets symmetrically', () => {
    expect([0, 1].map((i) => parallelOffset(i, 2))).toEqual([-0.5, 0.5])
    expect([0, 1, 2].map((i) => parallelOffset(i, 3))).toEqual([-1, 0, 1])
  })
})

describe('system boundary', () => {
  it('surrounds the use cases with padding', () => {
    const fallback = { x: 0, y: 0, w: 10, h: 10 }
    expect(
      boundaryBox(
        [
          { x: 100, y: 50, w: 160, h: 64 },
          { x: 120, y: 200, w: 200, h: 64 },
        ],
        fallback,
      ),
    ).toEqual({ x: 68, y: 18, w: 284, h: 278 })
    expect(boundaryBox([], fallback)).toBe(fallback)
  })
})

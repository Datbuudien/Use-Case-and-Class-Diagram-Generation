import { describe, expect, it } from 'vitest'
import {
  anchorAt,
  anchorPoint,
  BOUNDARY_HEADER,
  BOUNDARY_PADDING,
  boundaryBox,
  edgeGeometry,
  edgeShape,
  endLabelPoint,
  frameContent,
  isInside,
  outlineDepth,
  outlinePoint,
  parallelOffset,
  PARALLEL_GAP,
  SIDE_ANCHORS,
  type Box,
} from './geometry'

const box = { x: 0, y: 0, w: 100, h: 50 }

describe('the figure of an actor', () => {
  // A 96 × 88 actor node: the arms of the figure are at y = 28, between x = 33 and x = 63.
  const actor = edgeShape('actor', { x: 0, y: 0, w: 96, h: 88 })

  it('meets a level line at the tip of its arm, not at the edge of the node', () => {
    expect(outlinePoint(actor, 'rect', { x: 500, y: 28 })).toEqual({ x: 63, y: 28 })
    expect(outlinePoint(actor, 'rect', { x: -500, y: 28 })).toEqual({ x: 33, y: 28 })
  })

  it('leaves downwards below its name, and upwards at the top of the node', () => {
    expect(outlinePoint(actor, 'rect', { x: 48, y: 500 })).toEqual({ x: 48, y: 88 })
    expect(outlinePoint(actor, 'rect', { x: 48, y: -500 })).toEqual({ x: 48, y: 0 })
  })

  it('puts the side anchors on the arms and reads them back', () => {
    for (const side of ['left', 'right'] as const) {
      const point = anchorPoint(actor, 'rect', SIDE_ANCHORS[side])
      expect(point).toEqual({ x: side === 'left' ? 33 : 63, y: 28 })
      expect(anchorAt(actor, 'rect', point)).toBeCloseTo(SIDE_ANCHORS[side])
    }
    const low = anchorPoint(actor, 'rect', 0.45)
    expect(anchorAt(actor, 'rect', low)).toBeCloseTo(0.45)
  })

  it('leaves every other node on its whole box', () => {
    expect(edgeShape('class', box)).toBe(box)
  })
})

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
    ).toEqual({ x: 68, y: -10, w: 284, h: 306 })
    expect(boundaryBox([], fallback)).toBe(fallback)
  })

  it('keeps the title row of the frame free above the top use case', () => {
    const top = { x: 100, y: 50, w: 160, h: 64 }
    const frame = boundaryBox([top], { x: 0, y: 0, w: 10, h: 10 })
    expect(top.y - frame.y).toBe(BOUNDARY_PADDING + BOUNDARY_HEADER)
    expect(frameContent(frame)).toEqual({ x: 68, y: -10 + BOUNDARY_HEADER, w: 224, h: 64 + 2 * BOUNDARY_PADDING })
    expect(isInside(top, frameContent(frame))).toBe(true)
  })

  it('tells whether a use case lies inside a frame', () => {
    expect(isInside({ x: 10, y: 10, w: 20, h: 20 }, { x: 0, y: 0, w: 100, h: 50 })).toBe(true)
    expect(isInside({ x: 90, y: 10, w: 20, h: 20 }, { x: 0, y: 0, w: 100, h: 50 })).toBe(false)
  })
})

describe('anchors', () => {
  const rect: Box = { x: 0, y: 0, w: 100, h: 50 }

  it('puts the side centres and corners of a rectangle where they belong', () => {
    expect(anchorPoint(rect, 'rect', SIDE_ANCHORS.top)).toEqual({ x: 50, y: 0 })
    expect(anchorPoint(rect, 'rect', SIDE_ANCHORS.right)).toEqual({ x: 100, y: 25 })
    expect(anchorPoint(rect, 'rect', SIDE_ANCHORS.bottom)).toEqual({ x: 50, y: 50 })
    expect(anchorPoint(rect, 'rect', SIDE_ANCHORS.left)).toEqual({ x: 0, y: 25 })
    expect(anchorPoint(rect, 'rect', 0)).toEqual({ x: 0, y: 0 })
    expect(anchorPoint(rect, 'rect', 0.5)).toEqual({ x: 100, y: 50 })
    expect(anchorPoint(rect, 'rect', 1.125)).toEqual({ x: 50, y: 0 })
  })

  it('puts the side centres of an ellipse on its axes', () => {
    const point = (t: number) => anchorPoint(rect, 'ellipse', t)
    expect(point(SIDE_ANCHORS.top).x).toBeCloseTo(50)
    expect(point(SIDE_ANCHORS.top).y).toBeCloseTo(0)
    expect(point(SIDE_ANCHORS.right).x).toBeCloseTo(100)
    expect(point(SIDE_ANCHORS.bottom).y).toBeCloseTo(50)
    expect(point(SIDE_ANCHORS.left).x).toBeCloseTo(0)
  })

  it('maps a point of the outline back to its anchor on both outlines', () => {
    for (const outline of ['rect', 'ellipse'] as const) {
      for (const t of [0.01, 0.1, 0.2, 0.3, 0.45, 0.55, 0.7, 0.8, 0.95]) {
        expect(anchorAt(rect, outline, anchorPoint(rect, outline, t))).toBeCloseTo(t, 6)
      }
    }
  })

  it('snaps a point near a rectangle to its nearest side', () => {
    expect(anchorAt(rect, 'rect', { x: 95, y: 30 })).toBeCloseTo((1 + 30 / 50) / 4)
    expect(anchorAt(rect, 'rect', { x: 140, y: 25 })).toBeCloseTo(SIDE_ANCHORS.right)
    expect(anchorAt(rect, 'rect', { x: 50, y: -20 })).toBeCloseTo(SIDE_ANCHORS.top)
  })

  it('stays at the same relative place when the node moves or is resized', () => {
    const t = anchorAt(rect, 'rect', { x: 100, y: 10 })
    const shifted = anchorPoint({ x: 500, y: 300, w: 100, h: 50 }, 'rect', t)
    expect([shifted.x, shifted.y]).toEqual([600, expect.closeTo(310)])
    const resized = anchorPoint({ x: 0, y: 0, w: 200, h: 200 }, 'rect', t)
    expect([resized.x, resized.y]).toEqual([200, expect.closeTo(40)])
    const u = anchorAt(rect, 'ellipse', { x: 50, y: 50 })
    const moved = anchorPoint({ x: 1000, y: 0, w: 300, h: 80 }, 'ellipse', u)
    expect(moved.x).toBeCloseTo(1150)
    expect(moved.y).toBeCloseTo(80)
  })

  it('measures how deep a point is inside a node', () => {
    expect(outlineDepth(rect, 'rect', { x: 50, y: 25 })).toBe(0)
    expect(outlineDepth(rect, 'rect', { x: 100, y: 25 })).toBe(1)
    expect(outlineDepth(rect, 'ellipse', { x: 75, y: 25 })).toBeCloseTo(0.5)
  })

  it('pins the ends that have an anchor and lets the others float towards them', () => {
    const left = { box: { x: 0, y: 0, w: 100, h: 50 }, outline: 'rect' as const }
    const right = { box: { x: 300, y: 0, w: 100, h: 50 }, outline: 'rect' as const }
    const pinned = edgeGeometry({ ...left, anchor: SIDE_ANCHORS.bottom }, { ...right, anchor: SIDE_ANCHORS.top }, 0)
    expect(pinned.source).toEqual({ x: 50, y: 50 })
    expect(pinned.target).toEqual({ x: 350, y: 0 })
    const half = edgeGeometry(left, { ...right, anchor: SIDE_ANCHORS.top }, 0)
    expect(half.target).toEqual({ x: 350, y: 0 })
    // The floating source aims at the pinned point, not at the target's centre.
    expect(half.source).toEqual(outlinePoint(left.box, 'rect', { x: 350, y: 0 }))
  })

  it('keeps parallel pinned edges apart and on their anchors', () => {
    const left = { box: { x: 0, y: 0, w: 100, h: 50 }, outline: 'rect' as const, anchor: SIDE_ANCHORS.right }
    const right = { box: { x: 300, y: 0, w: 100, h: 50 }, outline: 'rect' as const, anchor: SIDE_ANCHORS.left }
    const a = edgeGeometry(left, right, -0.5)
    const b = edgeGeometry(left, right, 0.5)
    expect(a.source).toEqual({ x: 100, y: 25 })
    expect(b.target).toEqual({ x: 300, y: 25 })
    expect(Math.abs(a.label.y - b.label.y)).toBeCloseTo(PARALLEL_GAP)
  })
})

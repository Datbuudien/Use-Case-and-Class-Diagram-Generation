// Pure geometry for floating UML edges and the system boundary (no React, no DOM).

export type Point = { x: number; y: number }
export type Box = { x: number; y: number; w: number; h: number }
export type Outline = 'rect' | 'ellipse'

/** Distance between parallel edges of the same node pair. */
export const PARALLEL_GAP = 16
/** Space between the use cases and the system boundary. */
export const BOUNDARY_PADDING = 32

export const centerOf = (box: Box): Point => ({ x: box.x + box.w / 2, y: box.y + box.h / 2 })

/** Point where the ray from the centre of `box` towards `toward` leaves its outline. */
export function outlinePoint(box: Box, outline: Outline, toward: Point): Point {
  const center = centerOf(box)
  const dx = toward.x - center.x
  const dy = toward.y - center.y
  if ((dx === 0 && dy === 0) || box.w <= 0 || box.h <= 0) return center
  const halfW = box.w / 2
  const halfH = box.h / 2
  const scale =
    outline === 'ellipse'
      ? 1 / Math.sqrt((dx * dx) / (halfW * halfW) + (dy * dy) / (halfH * halfH))
      : Math.min(dx === 0 ? Infinity : halfW / Math.abs(dx), dy === 0 ? Infinity : halfH / Math.abs(dy))
  return { x: center.x + dx * scale, y: center.y + dy * scale }
}

export type EdgeEnd = { box: Box; outline: Outline }

export type EdgeGeometry = {
  path: string
  source: Point
  target: Point
  label: Point
  /** Points used to orient labels at each end (towards the other end of the curve). */
  sourceToward: Point
  targetToward: Point
}

/**
 * Straight edge between outlines, or a quadratic curve when several edges join the same pair of nodes.
 * `offsetIndex` is the signed position of this edge in its group, relative to the pair's canonical direction.
 */
export function edgeGeometry(source: EdgeEnd, target: EdgeEnd, offsetIndex: number): EdgeGeometry {
  const from = centerOf(source.box)
  const to = centerOf(target.box)
  if (offsetIndex === 0) {
    const start = outlinePoint(source.box, source.outline, to)
    const end = outlinePoint(target.box, target.outline, from)
    return {
      path: `M ${start.x},${start.y} L ${end.x},${end.y}`,
      source: start,
      target: end,
      label: { x: (start.x + end.x) / 2, y: (start.y + end.y) / 2 },
      sourceToward: end,
      targetToward: start,
    }
  }
  const length = Math.hypot(to.x - from.x, to.y - from.y) || 1
  const normal = { x: -(to.y - from.y) / length, y: (to.x - from.x) / length }
  // A quadratic curve peaks halfway to its control point: double the offset to separate edges by PARALLEL_GAP.
  const bend = 2 * offsetIndex * PARALLEL_GAP
  const control = { x: (from.x + to.x) / 2 + normal.x * bend, y: (from.y + to.y) / 2 + normal.y * bend }
  const start = outlinePoint(source.box, source.outline, control)
  const end = outlinePoint(target.box, target.outline, control)
  return {
    path: `M ${start.x},${start.y} Q ${control.x},${control.y} ${end.x},${end.y}`,
    source: start,
    target: end,
    label: { x: 0.25 * start.x + 0.5 * control.x + 0.25 * end.x, y: 0.25 * start.y + 0.5 * control.y + 0.25 * end.y },
    sourceToward: control,
    targetToward: control,
  }
}

/** Position of an end label (multiplicity): a little along the edge and a little to its side. */
export function endLabelPoint(end: Point, toward: Point, along = 18, across = 10): Point {
  const length = Math.hypot(toward.x - end.x, toward.y - end.y) || 1
  const ux = (toward.x - end.x) / length
  const uy = (toward.y - end.y) / length
  return { x: end.x + ux * along - uy * across, y: end.y + uy * along + ux * across }
}

/** Signed offsets for `count` parallel edges: 0 alone, ±0.5 for two, -1/0/1 for three… */
export const parallelOffset = (index: number, count: number): number => index - (count - 1) / 2

/** Bounding box of the use cases plus padding, or `fallback` when there are none. */
export function boundaryBox(boxes: readonly Box[], fallback: Box, padding = BOUNDARY_PADDING): Box {
  if (boxes.length === 0) return fallback
  const minX = Math.min(...boxes.map((box) => box.x))
  const minY = Math.min(...boxes.map((box) => box.y))
  const maxX = Math.max(...boxes.map((box) => box.x + box.w))
  const maxY = Math.max(...boxes.map((box) => box.y + box.h))
  return { x: minX - padding, y: minY - padding, w: maxX - minX + 2 * padding, h: maxY - minY + 2 * padding }
}

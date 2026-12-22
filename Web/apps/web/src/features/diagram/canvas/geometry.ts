// Pure geometry for floating UML edges and the system boundary (no React, no DOM).

export type Point = { x: number; y: number }
/** `hubY` is where edges aim on a figure whose visual middle is not the middle of its box (the arms of an actor). */
export type Box = { x: number; y: number; w: number; h: number; hubY?: number }
export type Outline = 'rect' | 'ellipse'

/** Distance between parallel edges of the same node pair. */
export const PARALLEL_GAP = 16
/** Space between the use cases and the system boundary. */
export const BOUNDARY_PADDING = 32
/**
 * Height of the boundary title row (frame padding + name label, see SystemBoundaryNode). The frame keeps it free above
 * the use cases, and a use case under it does not count as inside a frame sized by hand.
 */
export const BOUNDARY_HEADER = 28

/** Use cases are ellipses; every other node meets its edges on its bounding box. */
export const outlineOf = (nodeType: string | undefined): Outline => (nodeType === 'usecase' ? 'ellipse' : 'rect')

/** The stick figure inside an actor node: half the width of its arms and their height below the top of the node. */
const ACTOR_ARMS = { halfWidth: 15, y: 28 }

/** The part of a node's box its edges meet: the whole box, except for an actor, whose figure is narrower. */
export function edgeShape(nodeType: string | undefined, box: Box): Box {
  if (nodeType !== 'actor' || box.w <= 0 || box.h <= 0) return box
  return {
    x: box.x + box.w / 2 - ACTOR_ARMS.halfWidth,
    y: box.y,
    w: 2 * ACTOR_ARMS.halfWidth,
    // The full height stays, so a line leaving downwards never crosses the name under the figure.
    h: box.h,
    hubY: box.y + ACTOR_ARMS.y,
  }
}

export const centerOf = (box: Box): Point => ({ x: box.x + box.w / 2, y: box.hubY ?? box.y + box.h / 2 })

/** Height at fraction `f` of a vertical side: the middle of the side sits on the hub, so a side anchor meets it. */
function sideY(box: Box, f: number): number {
  const hub = centerOf(box).y
  return f <= 0.5 ? box.y + 2 * f * (hub - box.y) : hub + (2 * f - 1) * (box.y + box.h - hub)
}

/** The inverse of `sideY`. */
function sideFraction(box: Box, y: number): number {
  const hub = centerOf(box).y
  return y <= hub ? (y - box.y) / (2 * (hub - box.y)) : 0.5 + (y - hub) / (2 * (box.y + box.h - hub))
}

/** Point where the ray from the centre of `box` towards `toward` leaves its outline. */
export function outlinePoint(box: Box, outline: Outline, toward: Point): Point {
  const center = centerOf(box)
  const dx = toward.x - center.x
  const dy = toward.y - center.y
  if ((dx === 0 && dy === 0) || box.w <= 0 || box.h <= 0) return center
  const halfW = box.w / 2
  const halfH = box.h / 2
  // A rectangle's ray may start off-middle (hubY): the room up and down then differs.
  const roomY = dy < 0 ? center.y - box.y : box.y + box.h - center.y
  const scale =
    outline === 'ellipse'
      ? 1 / Math.sqrt((dx * dx) / (halfW * halfW) + (dy * dy) / (halfH * halfH))
      : Math.min(dx === 0 ? Infinity : halfW / Math.abs(dx), dy === 0 ? Infinity : roomY / Math.abs(dy))
  return { x: center.x + dx * scale, y: center.y + dy * scale }
}

/**
 * Anchors: a place on a node outline as a fraction `t` ∈ [0, 1) of it, clockwise from the top-left corner. A rectangle
 * gives each side a quarter whatever its length, and an ellipse is walked by its parametric angle, so an anchor stays at
 * the same relative place when the node moves or is resized. Side centres are 0.125 (top), 0.375 (right), 0.625
 * (bottom) and 0.875 (left) on both outlines.
 */
export const SIDE_ANCHORS = { top: 0.125, right: 0.375, bottom: 0.625, left: 0.875 } as const

const wrap = (t: number): number => ((t % 1) + 1) % 1

export function anchorPoint(box: Box, outline: Outline, t: number): Point {
  const at = wrap(t)
  if (outline === 'ellipse') {
    const angle = 2 * Math.PI * (at - SIDE_ANCHORS.right)
    const center = centerOf(box)
    return { x: center.x + (box.w / 2) * Math.cos(angle), y: center.y + (box.h / 2) * Math.sin(angle) }
  }
  const side = Math.min(3, Math.floor(at * 4))
  const f = at * 4 - side
  switch (side) {
    case 0:
      return { x: box.x + f * box.w, y: box.y }
    case 1:
      return { x: box.x + box.w, y: sideY(box, f) }
    case 2:
      return { x: box.x + box.w - f * box.w, y: box.y + box.h }
    default:
      return { x: box.x, y: sideY(box, 1 - f) }
  }
}

const clamp = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value))

/** Anchor of the outline place nearest to `point` (on a rectangle) or in its direction (on an ellipse). */
export function anchorAt(box: Box, outline: Outline, point: Point): number {
  if (box.w <= 0 || box.h <= 0) return SIDE_ANCHORS.top
  if (outline === 'ellipse') {
    const center = centerOf(box)
    const u = (point.x - center.x) / (box.w / 2)
    const v = (point.y - center.y) / (box.h / 2)
    if (u === 0 && v === 0) return SIDE_ANCHORS.top
    return wrap(Math.atan2(v, u) / (2 * Math.PI) + SIDE_ANCHORS.right)
  }
  const x = clamp(point.x, box.x, box.x + box.w)
  const y = clamp(point.y, box.y, box.y + box.h)
  const distances = [y - box.y, box.x + box.w - x, box.y + box.h - y, x - box.x]
  const side = distances.indexOf(Math.min(...distances))
  const down = sideFraction(box, y)
  const along = [(x - box.x) / box.w, down, (box.x + box.w - x) / box.w, 1 - down]
  return wrap((side + (along[side] as number)) / 4)
}

/**
 * How far `point` is from the centre of the node, in node units: 0 at the centre, 1 on the outline, more outside.
 * A drop deep inside a node (below DROP_PIN_DEPTH) leaves that end floating instead of pinning it.
 */
export function outlineDepth(box: Box, outline: Outline, point: Point): number {
  if (box.w <= 0 || box.h <= 0) return 0
  const center = centerOf(box)
  const u = Math.abs(point.x - center.x) / (box.w / 2)
  const v = Math.abs(point.y - center.y) / (box.h / 2)
  return outline === 'ellipse' ? Math.hypot(u, v) : Math.max(u, v)
}

export const DROP_PIN_DEPTH = 0.5

export const contains = (box: Box, point: Point, margin = 0): boolean =>
  point.x >= box.x - margin &&
  point.x <= box.x + box.w + margin &&
  point.y >= box.y - margin &&
  point.y <= box.y + box.h + margin

/** An end of an edge; with an anchor it is pinned there, otherwise it floats towards the other end. */
export type EdgeEnd = { box: Box; outline: Outline; anchor?: number }

const pinnedPoint = (end: EdgeEnd): Point | undefined =>
  end.anchor === undefined ? undefined : anchorPoint(end.box, end.outline, end.anchor)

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
 * A pinned end sits on its anchor; a floating end meets its outline towards the other end (its anchor, or its centre).
 */
export function edgeGeometry(source: EdgeEnd, target: EdgeEnd, offsetIndex: number): EdgeGeometry {
  const sourcePin = pinnedPoint(source)
  const targetPin = pinnedPoint(target)
  const from = sourcePin ?? centerOf(source.box)
  const to = targetPin ?? centerOf(target.box)
  if (offsetIndex === 0) {
    const start = sourcePin ?? outlinePoint(source.box, source.outline, to)
    const end = targetPin ?? outlinePoint(target.box, target.outline, from)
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
  const start = sourcePin ?? outlinePoint(source.box, source.outline, control)
  const end = targetPin ?? outlinePoint(target.box, target.outline, control)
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

/** Part of a boundary frame below its title row, where use cases belong. */
export const frameContent = (frame: Box, header = BOUNDARY_HEADER): Box => ({
  x: frame.x,
  y: frame.y + header,
  w: frame.w,
  h: Math.max(0, frame.h - header),
})

/** Whether `inner` lies entirely inside `outer` (a use case inside a custom boundary frame). */
export const isInside = (inner: Box, outer: Box): boolean =>
  inner.x >= outer.x &&
  inner.y >= outer.y &&
  inner.x + inner.w <= outer.x + outer.w &&
  inner.y + inner.h <= outer.y + outer.h

/** Bounding box of the use cases plus padding and the title row on top, or `fallback` when there are none. */
export function boundaryBox(
  boxes: readonly Box[],
  fallback: Box,
  padding = BOUNDARY_PADDING,
  header = BOUNDARY_HEADER,
): Box {
  if (boxes.length === 0) return fallback
  const minX = Math.min(...boxes.map((box) => box.x))
  const minY = Math.min(...boxes.map((box) => box.y))
  const maxX = Math.max(...boxes.map((box) => box.x + box.w))
  const maxY = Math.max(...boxes.map((box) => box.y + box.h))
  const top = padding + header
  return { x: minX - padding, y: minY - top, w: maxX - minX + 2 * padding, h: maxY - minY + padding + top }
}

// Keys, origins and fractional positions of the Yjs document. IR ids are never used as keys (they are
// regenerated on every export); positions are fractional-indexing strings compared with plain `<`.
import { generateKeyBetween, generateNKeysBetween } from 'fractional-indexing'
import { nanoid } from 'nanoid'

/** Origin of every change made by the current user. Local only — never used to inform other clients. */
export const LOCAL_ORIGIN = Symbol('local-user')

export const newKey = (): string => nanoid(12)

export type Positioned = { key: string; pos: string }

/** Document order: `pos`, then `key` as tie-break (two clients may generate the same position). */
export const comparePositioned = (a: Positioned, b: Positioned): number => {
  if (a.pos !== b.pos) return a.pos < b.pos ? -1 : 1
  if (a.key !== b.key) return a.key < b.key ? -1 : 1
  return 0
}

export const sortPositioned = <T extends Positioned>(items: Iterable<T>): T[] => [...items].sort(comparePositioned)

/** Position after every given position. */
export const positionAfter = (positions: Iterable<string>): string => {
  let last: string | null = null
  for (const pos of positions) if (last === null || pos > last) last = pos
  return generateKeyBetween(last, null)
}

/**
 * Final positions for a list in its desired order, keeping existing positions whenever they are already in order.
 * `existing[i]` is the current position of item i, or null for a new item. Only out-of-order items get a new position.
 */
export function orderedPositions(existing: ReadonlyArray<string | null>): string[] {
  const result: string[] = []
  let lower: string | null = null
  const isAbove = (pos: string | null): pos is string => pos !== null && (lower === null || pos > lower)
  for (const [index, current] of existing.entries()) {
    const pos: string = isAbove(current)
      ? current
      : generateKeyBetween(lower, existing.slice(index + 1).find(isAbove) ?? null)
    result.push(pos)
    lower = pos
  }
  return result
}

/** Positions after moving `items[from]` to index `to`; renumbers the whole list when neighbours share a position. */
export function positionsAfterMove(items: readonly Positioned[], from: number, to: number): Map<string, string> {
  const moved = items[from]
  if (!moved || to < 0 || to >= items.length || from === to) return new Map()
  const rest = items.filter((_, index) => index !== from)
  const before = rest[to - 1]?.pos ?? null
  const after = rest[to]?.pos ?? null
  if (before === null || after === null || before < after) {
    return new Map([[moved.key, generateKeyBetween(before, after)]])
  }
  const reordered = [...rest.slice(0, to), moved, ...rest.slice(to)]
  const positions = generateNKeysBetween(null, null, reordered.length)
  return new Map(positions.map((pos, index) => [reordered[index]!.key, pos]))
}

// Awareness state of the other people in the document. Everything here comes from another browser, so it is parsed
// at the boundary: a peer on an older build (or a broken one) must not be able to break the canvas.
import { z } from 'zod'

const UserFieldSchema = z.object({ id: z.string().min(1), name: z.string() })

const CursorFieldSchema = z.object({
  diagramId: z.string().min(1),
  x: z.number().finite(),
  y: z.number().finite(),
})

const SelectionFieldSchema = z.object({
  diagramId: z.string().min(1),
  keys: z.array(z.string().min(1)),
})

const AwarenessStateSchema = z.record(z.string(), z.unknown())

/**
 * Only the identity decides whether a peer counts. Its cursor and selection are read field by field, so a peer on an
 * older build keeps its avatar even when the shape of one of those fields has moved on.
 */
const readField = <T>(schema: z.ZodType<T>, value: unknown): T | null => {
  const parsed = schema.safeParse(value)
  return parsed.success ? parsed.data : null
}

export type PeerCursor = z.infer<typeof CursorFieldSchema>
export type PeerSelection = z.infer<typeof SelectionFieldSchema>

export type Peer = {
  /** Yjs connection id: unique per tab, so one person with two tabs is two peers. */
  clientId: number
  userId: string
  name: string
  color: string
  initials: string
  cursor: PeerCursor | null
  selection: PeerSelection | null
}

/**
 * Colour of a person, derived from their account id rather than sent over the wire: every client computes the same
 * colour for the same person, and a peer cannot paint itself in the colour of someone else. At this lightness every
 * hue carries white text at 4.5:1 and stands out at 3:1 from the canvas, in light and in dark mode.
 */
export function peerColor(userId: string): string {
  let hash = 0
  for (const char of userId) hash = (hash * 31 + char.charCodeAt(0)) % 360
  return `oklch(0.53 0.15 ${hash})`
}

/** One or two letters for an avatar; falls back to the account id when the display name is empty. */
export function initialsOf(name: string, userId: string): string {
  const words = name.trim().split(/\s+/).filter(Boolean)
  if (words.length === 0) return userId.slice(0, 2).toUpperCase()
  const letters = words.length === 1 ? words[0]!.slice(0, 2) : `${words[0]![0]}${words.at(-1)![0]}`
  return letters.toUpperCase()
}

const UNNAMED = '?'

/**
 * The other clients of the document, in a stable order (by client id) so avatars do not jump around.
 * The own state and anything that does not parse are left out.
 */
export function readPeers(states: Map<number, unknown>, selfClientId: number): Peer[] {
  const peers: Peer[] = []
  for (const [clientId, state] of states) {
    if (clientId === selfClientId) continue
    const fields = readField(AwarenessStateSchema, state)
    const user = fields && readField(UserFieldSchema, fields.user)
    if (!fields || !user) continue
    peers.push({
      clientId,
      userId: user.id,
      name: user.name.trim() || UNNAMED,
      color: peerColor(user.id),
      initials: initialsOf(user.name, user.id),
      cursor: readField(CursorFieldSchema, fields.cursor),
      selection: readField(SelectionFieldSchema, fields.selection),
    })
  }
  return peers.sort((a, b) => a.clientId - b.clientId)
}

/** One entry per person for the avatar row: two tabs of the same account are one avatar. */
export function uniquePeople(peers: readonly Peer[]): Peer[] {
  const byUser = new Map<string, Peer>()
  for (const peer of peers) if (!byUser.has(peer.userId)) byUser.set(peer.userId, peer)
  return [...byUser.values()]
}

/** Peers whose pointer is on this diagram, with their cursor position in flow coordinates. */
export function cursorsOn(peers: readonly Peer[], diagramId: string): (Peer & { cursor: PeerCursor })[] {
  return peers.flatMap((peer) => (peer.cursor?.diagramId === diagramId ? [{ ...peer, cursor: peer.cursor }] : []))
}

/**
 * Element key → colour of the peer who has it selected on this diagram. When several peers select the same element
 * the first one in client-id order wins, so everybody sees the same colour on it.
 */
export function selectionColorsOn(peers: readonly Peer[], diagramId: string): Map<string, string> {
  const colors = new Map<string, string>()
  for (const peer of peers) {
    if (peer.selection?.diagramId !== diagramId) continue
    for (const key of peer.selection.keys) if (!colors.has(key)) colors.set(key, peer.color)
  }
  return colors
}

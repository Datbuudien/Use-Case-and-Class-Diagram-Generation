// React bindings for the awareness of the provider. Like the document bindings, values are re-read lazily after a
// change and cached until the next one, which is what useSyncExternalStore requires.
//
// Cursors move about twenty times a second per person, so each view subscribes to the part it actually draws and
// keeps the previous value when that part has not changed: a pointer moving on someone else's screen must not make
// this canvas rebuild its nodes.
import type { HocuspocusProvider } from '@hocuspocus/provider'
import { useMemo, useSyncExternalStore } from 'react'
import { readPeers, selectionColorsOn, uniquePeople, type Peer } from './presence'

const NO_PEERS: Peer[] = []
const NO_SELECTION: ReadonlyMap<string, string> = new Map()

type Projection<T> = { empty: T; read: (peers: Peer[]) => T; same: (a: T, b: T) => boolean }

function awarenessStore<T>(provider: HocuspocusProvider | null, projection: Projection<T>) {
  let stale = true
  let value = projection.empty
  return {
    subscribe(onChange: () => void) {
      const awareness = provider?.awareness
      if (!awareness) return () => {}
      const handler = () => {
        stale = true
        onChange()
      }
      awareness.on('change', handler)
      return () => awareness.off('change', handler)
    },
    getSnapshot(): T {
      const awareness = provider?.awareness
      if (!awareness) return projection.empty
      if (stale) {
        stale = false
        const next = projection.read(readPeers(awareness.getStates(), awareness.clientID))
        // Keeping the previous value when it is equal is what stops a cursor move from re-rendering the canvas.
        if (!projection.same(value, next)) value = next
      }
      return value
    },
  }
}

function useAwareness<T>(provider: HocuspocusProvider | null, projection: Projection<T>): T {
  const store = useMemo(() => awarenessStore(provider, projection), [provider, projection])
  return useSyncExternalStore(store.subscribe, store.getSnapshot)
}

const ALL_PEERS: Projection<Peer[]> = { empty: NO_PEERS, read: (peers) => peers, same: () => false }

const samePeople = (a: readonly Peer[], b: readonly Peer[]) =>
  a.length === b.length && a.every((peer, index) => peer.userId === b[index]!.userId && peer.name === b[index]!.name)

const PEOPLE: Projection<Peer[]> = { empty: NO_PEERS, read: uniquePeople, same: samePeople }

const sameColors = (a: ReadonlyMap<string, string>, b: ReadonlyMap<string, string>) =>
  a.size === b.size && [...a].every(([key, color]) => b.get(key) === color)

/** Everyone in the document with their cursor: for the overlay that draws the pointers, and nothing else. */
export const useAwarenessPeers = (provider: HocuspocusProvider | null): Peer[] => useAwareness(provider, ALL_PEERS)

/** One entry per person, unchanged while people only move their pointer. */
export const usePresencePeople = (provider: HocuspocusProvider | null): Peer[] => useAwareness(provider, PEOPLE)

/** Element key → colour of the peer who has it selected on this diagram; stable while nobody changes selection. */
export function usePeerSelection(provider: HocuspocusProvider | null, diagramId: string): ReadonlyMap<string, string> {
  const projection = useMemo<Projection<ReadonlyMap<string, string>>>(
    () => ({
      empty: NO_SELECTION,
      read: (peers) => selectionColorsOn(peers, diagramId),
      same: sameColors,
    }),
    [diagramId],
  )
  return useAwareness(provider, projection)
}

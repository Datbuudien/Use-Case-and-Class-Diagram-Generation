import type { HocuspocusProvider } from '@hocuspocus/provider'
import { useCallback, useEffect, useMemo } from 'react'
import { throttle } from '@/shared/lib/throttle'
import type { PeerCursor } from './presence'

/** Cursor updates are sent at most this often: often enough to look continuous, rarely enough to stay cheap. */
const CURSOR_INTERVAL_MS = 50

export type PublishPresence = {
  /** Position in flow coordinates, or null when the pointer leaves the canvas. */
  publishCursor: (point: { x: number; y: number } | null) => void
}

/**
 * Publishes what the current user is doing to the other people in the document. Positions travel in flow
 * coordinates, never in screen pixels: everyone pans and zooms on their own, so a screen position would land
 * somewhere else on every other canvas.
 */
export function usePublishPresence(
  provider: HocuspocusProvider | null,
  diagramId: string,
  selectedKeys: readonly string[],
): PublishPresence {
  const sendCursor = useMemo(
    () => throttle((cursor: PeerCursor | null) => provider?.setAwarenessField('cursor', cursor), CURSOR_INTERVAL_MS),
    [provider],
  )

  // Leaving the diagram (tab switch, closing the editor) must take the cursor and the selection with it, or they
  // would stay frozen on the canvas of everybody else.
  useEffect(() => {
    return () => {
      sendCursor.cancel()
      provider?.setAwarenessField('cursor', null)
      provider?.setAwarenessField('selection', null)
    }
  }, [provider, diagramId, sendCursor])

  useEffect(() => {
    provider?.setAwarenessField('selection', { diagramId, keys: [...selectedKeys] })
  }, [provider, diagramId, selectedKeys])

  const publishCursor = useCallback(
    (point: { x: number; y: number } | null) =>
      sendCursor(point === null ? null : { diagramId, x: point.x, y: point.y }),
    [sendCursor, diagramId],
  )

  return { publishCursor }
}

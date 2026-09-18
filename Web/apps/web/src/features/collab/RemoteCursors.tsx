import type { HocuspocusProvider } from '@hocuspocus/provider'
import { ViewportPortal } from '@xyflow/react'
import { cursorsOn } from './presence'
import { useAwarenessPeers } from './use-awareness'

/**
 * Pointers of the other people, drawn inside the viewport so they sit in flow coordinates: they follow the diagram
 * when this user pans or zooms, and they land where the other person actually points.
 *
 * <p>This is the only view that follows every awareness change, which is why it subscribes here instead of taking
 * the peers from the canvas: a moving pointer then re-renders these few elements and nothing else.
 *
 * <p>`export-exclude` keeps them out of an exported image (see features/export).
 */
export function RemoteCursors({ provider, diagramId }: { provider: HocuspocusProvider | null; diagramId: string }) {
  const peers = useAwarenessPeers(provider)
  const pointing = cursorsOn(peers, diagramId)
  if (pointing.length === 0) return null

  return (
    <ViewportPortal>
      {pointing.map((peer) => (
        <div
          key={peer.clientId}
          data-testid={`remote-cursor-${peer.clientId}`}
          className="export-exclude pointer-events-none absolute top-0 left-0 z-50 flex items-start gap-1"
          style={{ transform: `translate(${peer.cursor.x}px, ${peer.cursor.y}px)` }}
        >
          <svg viewBox="0 0 16 16" className="size-4 shrink-0" style={{ fill: peer.color }} aria-hidden>
            <path d="M1 1 L1 12 L4.2 9.2 L6.4 14 L8.6 13 L6.4 8.4 L10.6 8.4 Z" />
          </svg>
          <span
            className="rounded px-1 py-0.5 text-[10px] leading-none font-medium whitespace-nowrap text-white"
            style={{ backgroundColor: peer.color }}
          >
            {peer.name}
          </span>
        </div>
      ))}
    </ViewportPortal>
  )
}

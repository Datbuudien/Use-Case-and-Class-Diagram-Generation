import { CloudCheck, CloudOff, CloudUpload, Eye } from 'lucide-react'
import { useEffect, useState } from 'react'
import { messages } from '@/messages'
import { cn } from '@/shared/lib/utils'
import { Badge } from '@/shared/ui/badge'
import { Spinner } from '@/shared/ui/spinner'
import type { CollabState } from './collab-context'

const STATUS_LABEL: Record<CollabState['status'], string> = {
  connecting: messages.collab.connecting,
  connected: messages.collab.connected,
  disconnected: messages.collab.disconnected,
}

/**
 * How long a change may be in flight before it is worth mentioning. Every edit is unacknowledged for a moment, and
 * the handshake of each (re)connect counts as one outstanding change until the server answers, so reporting the
 * number straight away would blink a warning at people whose connection is perfectly fine.
 */
const UNSYNCED_GRACE_MS = 800

function useSettled(value: number, delayMs: number): number {
  const pending = value > 0
  const [overdue, setOverdue] = useState(false)
  const [wasPending, setWasPending] = useState(pending)

  if (wasPending !== pending) {
    // Adjusting state while rendering, rather than in an effect: the warning has to disappear in the same frame
    // as the last acknowledgement, without a pass that still shows it.
    setWasPending(pending)
    if (!pending) setOverdue(false)
  }

  // The timer starts when work becomes outstanding and is not restarted while the count moves, so a steady stream
  // of edits does not keep resetting it.
  useEffect(() => {
    if (!pending) return
    const timer = setTimeout(() => setOverdue(true), delayMs)
    return () => clearTimeout(timer)
  }, [pending, delayMs])

  return overdue && pending ? value : 0
}

const STATUS_STYLE: Record<CollabState['status'], string> = {
  connecting: 'text-warning',
  connected: 'text-muted-foreground',
  disconnected: 'text-destructive',
}

function StatusIcon({ status }: { status: CollabState['status'] }) {
  if (status === 'connecting') return <Spinner className="size-3.5" />
  return status === 'connected' ? (
    <CloudCheck aria-hidden className="text-success size-3.5" />
  ) : (
    <CloudOff aria-hidden className="size-3.5" />
  )
}

/**
 * Connection of this tab to the collaboration server. In local mode there is no server to report on, so nothing is
 * shown; a viewer is told why the editor is inert. On a narrow screen the words of a good connection give way to
 * their icon, while anything wrong stays spelled out.
 */
export function CollabStatusBadge({ state }: { state: CollabState }) {
  const { provider, status, unsynced, role } = state
  const pending = useSettled(unsynced, UNSYNCED_GRACE_MS)

  return (
    <div className="flex shrink-0 items-center gap-2 text-xs" data-testid="collab-status">
      {role === 'viewer' && (
        <Badge tone="warning" title={messages.collab.viewerHint}>
          <Eye aria-hidden /> {messages.collab.viewer}
        </Badge>
      )}
      {provider && (
        <span
          data-status={status}
          title={status === 'connected' ? messages.collab.connectedHint : messages.collab.offlineHint}
          className={cn('flex items-center gap-1.5', STATUS_STYLE[status])}
        >
          <StatusIcon status={status} />
          <span className={status === 'connected' ? 'max-md:sr-only' : 'max-sm:sr-only'}>{STATUS_LABEL[status]}</span>
        </span>
      )}
      {provider && pending > 0 && (
        <span className="text-warning flex items-center gap-1.5" data-testid="collab-unsynced">
          <CloudUpload aria-hidden className="size-3.5" />
          <span className="max-lg:sr-only">{messages.collab.unsynced(pending)}</span>
        </span>
      )}
    </div>
  )
}

import { Eye, Wifi, WifiOff } from 'lucide-react'
import { useEffect, useState } from 'react'
import { messages } from '@/messages/vi'
import { cn } from '@/shared/lib/utils'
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

/**
 * Connection of this tab to the collaboration server. In local mode there is no server to report on, so nothing is
 * shown; a viewer is told why the editor is inert.
 */
export function CollabStatusBadge({ state }: { state: CollabState }) {
  const { provider, status, unsynced, role } = state
  const offline = status !== 'connected'
  const pending = useSettled(unsynced, UNSYNCED_GRACE_MS)

  return (
    <div className="flex items-center gap-2 text-xs" data-testid="collab-status">
      {role === 'viewer' && (
        <span
          title={messages.collab.viewerHint}
          className="border-border text-muted-foreground flex items-center gap-1 rounded border px-1.5 py-0.5"
        >
          <Eye className="size-3" /> {messages.collab.viewer}
        </span>
      )}
      {provider && (
        <span
          data-status={status}
          title={offline ? messages.collab.offlineHint : undefined}
          className={cn('flex items-center gap-1', offline ? 'text-destructive' : 'text-muted-foreground')}
        >
          {offline ? <WifiOff className="size-3" /> : <Wifi className="size-3" />}
          {STATUS_LABEL[status]}
        </span>
      )}
      {provider && pending > 0 && (
        <span className="flex items-center gap-1 text-amber-600 dark:text-amber-400" data-testid="collab-unsynced">
          <span className="size-1.5 rounded-full bg-current" aria-hidden />
          {messages.collab.unsynced(pending)}
        </span>
      )}
    </div>
  )
}

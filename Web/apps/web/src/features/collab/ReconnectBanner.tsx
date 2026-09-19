import { WifiOff } from 'lucide-react'
import { useEffect, useState } from 'react'
import { messages } from '@/messages/vi'
import { Button } from '@/shared/ui/button'
import type { CollabState } from './collab-context'

/**
 * A short outage is not worth a banner — the socket reconnects on its own with a growing delay, and a message that
 * appears and disappears on every blip is noise. This waits before saying anything.
 */
const OFFLINE_GRACE_MS = 3000

function useOfflineFor(offline: boolean, delayMs: number): boolean {
  const [shown, setShown] = useState(false)
  const [wasOffline, setWasOffline] = useState(offline)

  if (wasOffline !== offline) {
    // Adjusted while rendering so the banner disappears in the same frame as the reconnection.
    setWasOffline(offline)
    if (!offline) setShown(false)
  }

  useEffect(() => {
    if (!offline) return
    const timer = setTimeout(() => setShown(true), delayMs)
    return () => clearTimeout(timer)
  }, [offline, delayMs])

  return shown && offline
}

/**
 * Says what losing the connection means here — nothing is lost, work continues locally — and offers to try again
 * at once instead of waiting out the provider's backoff. Local mode has no server, so it has no banner.
 */
export function ReconnectBanner({ state }: { state: CollabState }) {
  const { provider, status } = state
  const offline = useOfflineFor(provider !== null && status !== 'connected', OFFLINE_GRACE_MS)
  if (!offline || !provider) return null

  return (
    <div
      role="status"
      data-testid="reconnect-banner"
      className="flex shrink-0 flex-wrap items-center gap-2 border-b border-amber-500/40 bg-amber-500/10 px-3 py-1.5 text-xs text-amber-900 dark:text-amber-200"
    >
      <WifiOff className="size-3.5 shrink-0" aria-hidden />
      <span className="font-medium">{messages.collab.offlineTitle}</span>
      <span className="min-w-0 flex-1">{messages.collab.offlineBanner}</span>
      <Button size="xs" variant="outline" onClick={() => void provider.connect()}>
        {messages.collab.retryNow}
      </Button>
    </div>
  )
}

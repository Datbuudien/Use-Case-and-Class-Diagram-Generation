import { messages } from '@/messages'
import { LoadingState } from '@/shared/ui/state-view'

/** Whole-page wait: a lazy route, or a page whose first request has not answered yet. */
export function RouteLoading() {
  return (
    <main className="flex min-h-svh items-center justify-center" aria-busy="true">
      <LoadingState label={messages.app.loading} />
    </main>
  )
}

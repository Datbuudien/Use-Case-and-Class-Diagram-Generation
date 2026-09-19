import { Loader2 } from 'lucide-react'
import { messages } from '@/messages/vi'

/** Whole-page wait: a lazy route, or a page whose first request has not answered yet. */
export function RouteLoading() {
  return (
    <main
      className="flex min-h-svh flex-col items-center justify-center gap-2 p-6 text-sm text-muted-foreground"
      aria-busy="true"
    >
      <p className="flex items-center gap-2">
        <Loader2 className="size-4 animate-spin" aria-hidden />
        {messages.app.loading}
      </p>
    </main>
  )
}

import { messages } from '@/messages/vi'

export function RouteLoading() {
  return (
    <main className="flex min-h-svh items-center justify-center p-6 text-sm text-muted-foreground" aria-busy="true">
      {messages.app.loading}
    </main>
  )
}

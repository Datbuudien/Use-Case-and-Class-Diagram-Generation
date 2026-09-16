import { messages } from '@/messages/vi'

export function HomePage() {
  return (
    <main className="flex min-h-svh flex-col items-center justify-center gap-2 p-6 text-center">
      <h1 className="text-2xl font-semibold">{messages.app.title}</h1>
      <p className="text-muted-foreground">{messages.app.home}</p>
    </main>
  )
}

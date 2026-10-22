import { Suspense } from 'react'
import { AppHeader } from '@/app/AppHeader'
import { RecentJobs } from '@/features/ai'
import { useSession } from '@/features/auth'
import { UsageDashboard } from '@/features/stats'
import { messages } from '@/messages/vi'

/** The signed-in user's AI usage: quota today, tokens per day and their jobs across projects (F8). */
export function UsagePage() {
  const session = useSession()
  return (
    <div className="min-h-svh">
      <AppHeader />
      <main className="mx-auto grid max-w-4xl gap-4 p-6">
        <h1 className="text-xl font-semibold">{messages.stats.usage.title}</h1>
        <Suspense fallback={<p className="text-muted-foreground text-sm">{messages.app.loading}</p>}>
          <UsageDashboard userId={session.data?.id ?? ''} />
        </Suspense>
        <RecentJobs />
      </main>
    </div>
  )
}

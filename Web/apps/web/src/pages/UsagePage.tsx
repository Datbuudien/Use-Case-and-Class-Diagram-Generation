import { Suspense } from 'react'
import { AppShell } from '@/app/AppShell'
import { RecentJobs } from '@/features/ai'
import { useSession } from '@/features/auth'
import { UsageDashboard } from '@/features/stats'
import { messages } from '@/messages'
import { PageHeader } from '@/shared/ui/page-header'
import { LoadingState } from '@/shared/ui/state-view'

/** The signed-in user's AI usage: quota today, tokens per day and their jobs across projects (F8). */
export function UsagePage() {
  const session = useSession()
  return (
    <AppShell>
      <div className="grid grid-cols-[minmax(0,1fr)] gap-6">
        <PageHeader title={messages.stats.usage.title} description={messages.stats.usage.description} />
        <Suspense fallback={<LoadingState label={messages.app.loading} />}>
          <UsageDashboard email={session.data?.email ?? ''} />
        </Suspense>
        <RecentJobs />
      </div>
    </AppShell>
  )
}

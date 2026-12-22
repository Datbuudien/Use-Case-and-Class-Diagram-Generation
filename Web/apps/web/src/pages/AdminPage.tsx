import { Suspense } from 'react'
import { AppShell } from '@/app/AppShell'
import { isAdmin, useSession } from '@/features/auth'
import { AdminDashboard } from '@/features/stats'
import { messages } from '@/messages'
import { PageHeader } from '@/shared/ui/page-header'
import { LoadingState } from '@/shared/ui/state-view'

/**
 * Platform-wide AI usage and per-user quota limits. The page only checks the role to avoid a screen of 403s; the
 * gateway and the stats service are what actually keep everyone else out.
 */
export function AdminPage() {
  const session = useSession()
  return (
    <AppShell>
      <div className="grid grid-cols-[minmax(0,1fr)] gap-6">
        <PageHeader title={messages.stats.admin.title} description={messages.stats.admin.description} />
        {isAdmin(session.data) ? (
          <Suspense fallback={<LoadingState label={messages.app.loading} />}>
            <AdminDashboard currentUserId={session.data?.id ?? ''} />
          </Suspense>
        ) : (
          <p role="alert" className="text-muted-foreground" data-testid="admin-forbidden">
            {messages.stats.forbidden}
          </p>
        )}
      </div>
    </AppShell>
  )
}

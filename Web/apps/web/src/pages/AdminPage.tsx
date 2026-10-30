import { Suspense } from 'react'
import { AppHeader } from '@/app/AppHeader'
import { isAdmin, useSession } from '@/features/auth'
import { AdminDashboard } from '@/features/stats'
import { messages } from '@/messages/vi'

/**
 * Platform-wide AI usage and per-user quota limits. The page only checks the role to avoid a screen of 403s; the
 * gateway and the stats service are what actually keep everyone else out.
 */
export function AdminPage() {
  const session = useSession()
  return (
    <div className="min-h-svh">
      <AppHeader />
      <main className="mx-auto grid max-w-6xl gap-6 px-4 py-8 sm:px-6">
        <h1 className="text-2xl font-semibold tracking-tight">{messages.stats.admin.title}</h1>
        {isAdmin(session.data) ? (
          <Suspense fallback={<p className="text-muted-foreground text-sm">{messages.app.loading}</p>}>
            <AdminDashboard currentUserId={session.data?.id ?? ''} />
          </Suspense>
        ) : (
          <p role="alert" className="text-muted-foreground" data-testid="admin-forbidden">
            {messages.stats.forbidden}
          </p>
        )}
      </main>
    </div>
  )
}

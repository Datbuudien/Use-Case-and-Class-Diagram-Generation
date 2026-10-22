import { cn } from 'cn'
import { NavLink } from 'react-router'
import { isAdmin, useSession, useSignOut } from '@/features/auth'
import { messages } from '@/messages/vi'
import { Button } from '@/shared/ui/button'

const linkClass = ({ isActive }: { isActive: boolean }) =>
  cn(
    'rounded-md px-2 py-1 text-sm transition-colors hover:bg-muted',
    isActive ? 'bg-muted font-medium text-foreground' : 'text-muted-foreground',
  )

/** The bar above every page outside the editor: where to go, who is signed in, and the way out. */
export function AppHeader() {
  const session = useSession()
  const signOut = useSignOut()

  return (
    <header className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-b px-6 py-3">
      <div className="flex flex-wrap items-center gap-4">
        <span className="font-semibold">{messages.app.title}</span>
        <nav aria-label={messages.nav.label} className="flex gap-1">
          <NavLink to="/" end className={linkClass} data-testid="nav-projects">
            {messages.nav.projects}
          </NavLink>
          <NavLink to="/usage" className={linkClass} data-testid="nav-usage">
            {messages.nav.usage}
          </NavLink>
          {/* Hidden from other accounts only as a courtesy: the gateway and the stats service refuse them anyway. */}
          {isAdmin(session.data) && (
            <NavLink to="/admin" className={linkClass} data-testid="nav-admin">
              {messages.nav.admin}
            </NavLink>
          )}
        </nav>
      </div>
      <div className="flex items-center gap-3">
        <span className="text-muted-foreground text-sm">{session.data?.displayName}</span>
        <Button variant="outline" size="sm" onClick={() => signOut.mutate()} disabled={signOut.isPending}>
          {messages.auth.signOut}
        </Button>
      </div>
    </header>
  )
}

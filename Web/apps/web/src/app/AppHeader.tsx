import { cn } from 'cn'
import { LogOut } from 'lucide-react'
import { NavLink } from 'react-router'
import { isAdmin, useSession, useSignOut } from '@/features/auth'
import { messages } from '@/messages'
import { Button } from '@/shared/ui/button'
import { LanguageToggle } from '@/shared/ui/language-toggle'
import { ThemeToggle } from '@/shared/ui/theme-toggle'
import { BrandMark } from '@/shared/ui/brand-mark'

const linkClass = ({ isActive }: { isActive: boolean }) =>
  cn(
    'rounded-full px-3 py-1.5 text-sm transition-colors',
    isActive
      ? 'bg-accent font-medium text-accent-foreground'
      : 'text-muted-foreground hover:bg-muted hover:text-foreground',
  )

const initialsOf = (name: string | undefined) =>
  (name ?? '')
    .split(/\s+/)
    .filter(Boolean)
    .slice(-2)
    .map((part) => part[0]?.toUpperCase())
    .join('')

/** The bar above every page outside the editor: where to go, who is signed in, and the way out. */
export function AppHeader() {
  const session = useSession()
  const signOut = useSignOut()
  const name = session.data?.displayName

  return (
    <header className="bg-card/85 sticky top-0 z-20 border-b backdrop-blur supports-[backdrop-filter]:bg-card/70">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-x-4 gap-y-2 px-4 py-2.5 sm:px-6">
        <div className="flex flex-wrap items-center gap-5">
          <BrandMark />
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
        <div className="flex items-center gap-2">
          <LanguageToggle />
          <ThemeToggle />
          {name && (
            <span className="flex items-center gap-2 text-sm">
              <span
                aria-hidden
                className="bg-brand-600 grid size-7 place-items-center rounded-full text-[11px] font-semibold text-white"
              >
                {initialsOf(name)}
              </span>
              <span className="text-muted-foreground hidden sm:inline">{name}</span>
            </span>
          )}
          <Button variant="outline" size="sm" onClick={() => signOut.mutate()} disabled={signOut.isPending}>
            <LogOut /> {messages.auth.signOut}
          </Button>
        </div>
      </div>
    </header>
  )
}

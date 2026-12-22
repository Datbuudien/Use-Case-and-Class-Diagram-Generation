import { ChartColumn, FolderKanban, LogOut, Menu, PanelLeftClose, PanelLeftOpen, ShieldCheck } from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { NavLink } from 'react-router'
import { isAdmin, useSession, useSignOut } from '@/features/auth'
import { messages } from '@/messages'
import { useStoredFlag } from '@/shared/lib/use-stored-flag'
import { cn } from '@/shared/lib/utils'
import { Avatar } from '@/shared/ui/avatar'
import { BrandLogo, BrandMark } from '@/shared/ui/brand-mark'
import { Hint } from '@/shared/ui/hint'
import { IconButton } from '@/shared/ui/icon-button'
import { LanguageToggle } from '@/shared/ui/language-toggle'
import { Sheet } from '@/shared/ui/sheet'
import { ThemeToggle } from '@/shared/ui/theme-toggle'

type Destination = { to: string; label: string; icon: LucideIcon; testId: string }

const PROJECTS: Destination = { to: '/', label: messages.nav.projects, icon: FolderKanban, testId: 'nav-projects' }
const USAGE: Destination = { to: '/usage', label: messages.nav.usage, icon: ChartColumn, testId: 'nav-usage' }
const ADMIN: Destination = { to: '/admin', label: messages.nav.admin, icon: ShieldCheck, testId: 'nav-admin' }

/** The frame of every page outside the editor: where to go on the left (a drawer on a phone), the page on the right. */
export function AppShell({ children }: { children: ReactNode }) {
  const [collapsed, setCollapsed] = useStoredFlag('uml-nav-collapsed', false)
  const [drawerOpen, setDrawerOpen] = useState(false)

  return (
    <div className="flex min-h-svh">
      <a
        href="#main"
        className="bg-primary text-primary-foreground sr-only z-50 rounded-md px-3 py-2 text-sm focus:not-sr-only focus:fixed focus:top-2 focus:left-2"
      >
        {messages.nav.skip}
      </a>

      <div
        className={cn(
          'bg-surface sticky top-0 hidden h-svh shrink-0 flex-col border-r transition-[width] duration-150 motion-reduce:transition-none md:flex',
          collapsed ? 'w-15' : 'w-60',
        )}
      >
        <div className={cn('flex h-14 shrink-0 items-center px-3', collapsed ? 'justify-center' : 'justify-between')}>
          {collapsed ? <BrandLogo /> : <BrandMark className="pl-1" />}
          {!collapsed && (
            <IconButton label={messages.nav.collapse} aria-expanded onClick={() => setCollapsed(true)}>
              <PanelLeftClose />
            </IconButton>
          )}
        </div>
        <SidebarBody collapsed={collapsed} />
        {collapsed && (
          <div className="flex justify-center border-t py-2">
            <IconButton
              label={messages.nav.expand}
              hintSide="right"
              aria-expanded={false}
              onClick={() => setCollapsed(false)}
            >
              <PanelLeftOpen />
            </IconButton>
          </div>
        )}
      </div>

      <div className="flex min-w-0 flex-1 flex-col">
        <div className="bg-surface sticky top-0 z-20 flex h-14 items-center gap-2 border-b px-3 md:hidden">
          <IconButton label={messages.nav.open} size="icon-lg" onClick={() => setDrawerOpen(true)}>
            <Menu />
          </IconButton>
          <BrandMark />
        </div>
        <main
          id="main"
          tabIndex={-1}
          className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 outline-none sm:px-8 sm:py-8"
        >
          {children}
        </main>
      </div>

      <Sheet open={drawerOpen} onOpenChange={setDrawerOpen} title={messages.nav.label}>
        <SidebarBody collapsed={false} onNavigate={() => setDrawerOpen(false)} />
      </Sheet>
    </div>
  )
}

function SidebarBody({ collapsed, onNavigate }: { collapsed: boolean; onNavigate?: () => void }) {
  const session = useSession()
  const signOut = useSignOut()
  const name = session.data?.displayName
  // Hidden from other accounts only as a courtesy: the gateway and the stats service refuse them anyway.
  const destinations = isAdmin(session.data) ? [PROJECTS, USAGE, ADMIN] : [PROJECTS, USAGE]

  const signOutButton = (
    <IconButton
      label={messages.auth.signOut}
      hintSide={collapsed ? 'right' : 'top'}
      disabled={signOut.isPending}
      onClick={() => signOut.mutate()}
    >
      <LogOut />
    </IconButton>
  )

  return (
    <>
      <nav aria-label={messages.nav.label} className="flex flex-1 flex-col gap-0.5 overflow-y-auto px-2 py-2">
        {destinations.map((destination) => (
          <SidebarLink key={destination.to} {...destination} collapsed={collapsed} onNavigate={onNavigate} />
        ))}
      </nav>
      <div className={cn('flex items-center gap-1 px-2 pb-1', collapsed ? 'flex-col' : 'justify-start')}>
        <ThemeToggle />
        <LanguageToggle compact={collapsed} />
      </div>
      <div className={cn('flex shrink-0 items-center gap-2 border-t p-2', collapsed && 'flex-col')}>
        {name && (
          <>
            <Avatar name={name} title={name} size="lg" />
            {!collapsed && <span className="min-w-0 flex-1 truncate text-sm font-medium">{name}</span>}
          </>
        )}
        {signOutButton}
      </div>
    </>
  )
}

function SidebarLink({
  to,
  label,
  icon: Icon,
  testId,
  collapsed,
  onNavigate,
}: Destination & { collapsed: boolean; onNavigate?: () => void }) {
  const link = (
    <NavLink
      to={to}
      end={to === '/'}
      data-testid={testId}
      aria-label={collapsed ? label : undefined}
      onClick={onNavigate}
      className={({ isActive }) =>
        cn(
          'focus-visible:ring-ring flex h-9 items-center gap-2.5 rounded-lg px-2.5 text-sm font-medium transition-colors duration-150 outline-none focus-visible:ring-2',
          collapsed && 'justify-center px-0',
          isActive ? 'bg-accent text-accent-foreground' : 'text-muted-foreground hover:bg-muted hover:text-foreground',
        )
      }
    >
      <Icon aria-hidden className="size-4.5 shrink-0" />
      {!collapsed && label}
    </NavLink>
  )
  return collapsed ? (
    <Hint label={label} side="right">
      {link}
    </Hint>
  ) : (
    link
  )
}

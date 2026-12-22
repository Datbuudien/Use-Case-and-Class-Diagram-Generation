import {
  ChartColumn,
  ChevronUp,
  Languages,
  Moon,
  Sun,
  UserRound,
  FolderKanban,
  LogOut,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  ShieldCheck,
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { NavLink } from 'react-router'
import { isAdmin, useSession, useSignOut } from '@/features/auth'
import { messages } from '@/messages'
import { useStoredFlag } from '@/shared/lib/use-stored-flag'
import { cn } from '@/shared/lib/utils'
import { Avatar } from '@/shared/ui/avatar'
import { BrandMark } from '@/shared/ui/brand-mark'
import { Hint } from '@/shared/ui/hint'
import { IconButton } from '@/shared/ui/icon-button'
import { locale, setLocale } from '@/shared/lib/locale'
import { useColorScheme } from '@/shared/lib/use-color-scheme'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuTrigger,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
} from '@/shared/ui/dropdown-menu'
import { Sheet } from '@/shared/ui/sheet'

type Destination = { to: string; label: string; icon: LucideIcon; testId: string }

const PROJECTS: Destination = { to: '/', label: messages.nav.projects, icon: FolderKanban, testId: 'nav-projects' }
const USAGE: Destination = { to: '/usage', label: messages.nav.usage, icon: ChartColumn, testId: 'nav-usage' }
const ADMIN: Destination = { to: '/admin', label: messages.nav.admin, icon: ShieldCheck, testId: 'nav-admin' }

/** The frame of every page outside the editor: where to go on the left (a drawer on a phone), the page on the right. */
export function AppShell({ children, wide = false }: { children: ReactNode; wide?: boolean }) {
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
          collapsed ? 'w-15' : 'w-54',
        )}
      >
        <div
          className={cn(
            'flex h-16 border-b shrink-0 items-center px-3',
            collapsed ? 'justify-center' : 'justify-between',
          )}
        >
          {!collapsed && <BrandMark className="pl-1" />}
          <IconButton
            label={collapsed ? messages.nav.expand : messages.nav.collapse}
            hintSide="right"
            aria-expanded={!collapsed}
            onClick={() => setCollapsed(!collapsed)}
          >
            {collapsed ? <PanelLeftOpen /> : <PanelLeftClose />}
          </IconButton>
        </div>
        <SidebarBody collapsed={collapsed} />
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
          className={cn(
            'mx-auto w-full flex-1 px-4 py-6 outline-none sm:px-8 sm:py-8',
            wide ? 'max-w-[112rem] lg:px-10 xl:px-14 xl:py-10' : 'max-w-6xl',
          )}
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

  const { scheme, toggle } = useColorScheme()
  const [expanded, setExpanded] = useState<'theme' | 'language' | null>(null)
  const label = messages.nav
  const accountName = name || session.data?.email || label.account

  return (
    <>
      <nav aria-label={messages.nav.label} className="flex flex-1 flex-col gap-1 overflow-y-auto px-2 py-5">
        {!collapsed && (
          <span className="text-muted-foreground mb-2 px-3 text-xs font-semibold tracking-wider uppercase">
            {messages.nav.workspace}
          </span>
        )}
        {destinations.map((destination) => (
          <SidebarLink key={destination.to} {...destination} collapsed={collapsed} onNavigate={onNavigate} />
        ))}
      </nav>

      <div className="shrink-0 border-t p-2">
        <DropdownMenu onOpenChange={() => setExpanded(null)}>
          <DropdownMenuTrigger asChild>
            <button
              type="button"
              aria-label={label.account + ' · ' + accountName}
              title={collapsed ? accountName : undefined}
              className={cn(
                'group flex w-full items-center gap-2 rounded-lg py-2 text-sm font-medium hover:bg-muted data-[state=open]:bg-muted focus-visible:ring-2 focus-visible:ring-ring',
                collapsed ? 'justify-center' : 'px-2',
              )}
            >
              {name ? <Avatar name={name} size="lg" /> : <UserRound className="size-5" />}
              {!collapsed && (
                <>
                  <span className="flex-1 text-left truncate">{accountName}</span>
                  <ChevronUp className="text-muted-foreground size-4 shrink-0 group-data-[state=open]:rotate-180" />
                </>
              )}
            </button>
          </DropdownMenuTrigger>
          <DropdownMenuContent
            side="top"
            align="start"
            sideOffset={8}
            className={cn('max-w-[calc(100vw-1rem)] rounded-xl p-1', collapsed && 'w-50')}
          >
            <DropdownMenuLabel>
              <span className="block truncate">{accountName}</span>
              {name && (
                <span className="block truncate text-xs font-normal text-muted-foreground">{session.data?.email}</span>
              )}
            </DropdownMenuLabel>
            <DropdownMenuSeparator />

            <DropdownMenuItem
              className="min-h-10 gap-1.5 text-[13px]"
              aria-expanded={expanded === 'theme'}
              onSelect={(event) => {
                event.preventDefault()
                setExpanded(expanded === 'theme' ? null : 'theme')
              }}
            >
              {scheme === 'dark' ? <Moon /> : <Sun />}
              {label.appearance}
              <span className="ml-auto truncate text-xs text-muted-foreground">{label[scheme]}</span>
              <ChevronUp className={cn('size-3!', expanded !== 'theme' && 'rotate-180')} />
            </DropdownMenuItem>
            {expanded === 'theme' && (
              <DropdownMenuRadioGroup
                value={scheme}
                onValueChange={(value) => {
                  if (value !== scheme) toggle()
                }}
              >
                {(['light', 'dark'] as const).map((mode) => (
                  <DropdownMenuRadioItem key={mode} value={mode}>
                    {label[mode]}
                  </DropdownMenuRadioItem>
                ))}
              </DropdownMenuRadioGroup>
            )}

            <DropdownMenuItem
              className="min-h-10 gap-1.5 text-[13px]"
              aria-expanded={expanded === 'language'}
              onSelect={(event) => {
                event.preventDefault()
                setExpanded(expanded === 'language' ? null : 'language')
              }}
            >
              <Languages />
              {label.language}
              <span className="ml-auto truncate text-xs text-muted-foreground">
                {locale === 'vi' ? 'Tiếng Việt' : 'English'}
              </span>
              <ChevronUp className={cn('size-3!', expanded !== 'language' && 'rotate-180')} />
            </DropdownMenuItem>
            {expanded === 'language' && (
              <DropdownMenuRadioGroup
                value={locale}
                onValueChange={(value) => {
                  if (value !== locale && (value === 'vi' || value === 'en')) setLocale(value)
                }}
              >
                <DropdownMenuRadioItem value="vi">Tiếng Việt</DropdownMenuRadioItem>
                <DropdownMenuRadioItem value="en">English</DropdownMenuRadioItem>
              </DropdownMenuRadioGroup>
            )}
            <DropdownMenuSeparator />
            <DropdownMenuItem
              className="min-h-10"
              variant="destructive"
              disabled={signOut.isPending}
              onSelect={() => signOut.mutate()}
            >
              <LogOut />
              {messages.auth.signOut}
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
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
          'focus-visible:ring-ring flex h-10 items-center gap-2.5 rounded-lg px-2.5 text-sm font-medium transition-colors duration-150 outline-none focus-visible:ring-2',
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

import { Monitor, Moon, Sun } from 'lucide-react'
import { messages } from '@/messages/vi'
import { useColorScheme } from '@/shared/lib/use-color-scheme'
import { Button } from './button'

const ICONS = { system: Monitor, light: Sun, dark: Moon } as const

/** One button stepping through system → light → dark; the icon shows the current choice. */
export function ThemeToggle() {
  const { preference, cycle } = useColorScheme()
  const Icon = ICONS[preference]
  const label = messages.theme[preference]
  return (
    <Button variant="ghost" size="icon-sm" aria-label={label} title={label} data-testid="theme-toggle" onClick={cycle}>
      <Icon />
    </Button>
  )
}

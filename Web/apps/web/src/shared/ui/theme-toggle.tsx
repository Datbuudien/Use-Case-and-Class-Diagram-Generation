import { Moon, Sun } from 'lucide-react'
import type { ComponentProps } from 'react'
import { messages } from '@/messages'
import { useColorScheme } from '@/shared/lib/use-color-scheme'
import { Button } from './button'

/** One button switching between light and dark; the icon shows the mode a click goes to. */
export function ThemeToggle({ size = 'icon' }: Pick<ComponentProps<typeof Button>, 'size'>) {
  const { scheme, toggle } = useColorScheme()
  const label = scheme === 'dark' ? messages.theme.toLight : messages.theme.toDark
  return (
    <Button
      variant="ghost"
      size={size}
      aria-label={label}
      aria-pressed={scheme === 'dark'}
      title={label}
      data-testid="theme-toggle"
      onClick={toggle}
    >
      {scheme === 'dark' ? <Sun /> : <Moon />}
    </Button>
  )
}

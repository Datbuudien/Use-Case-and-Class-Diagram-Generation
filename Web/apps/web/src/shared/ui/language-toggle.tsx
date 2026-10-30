import { Languages } from 'lucide-react'
import { messages } from '@/messages'
import { locale, setLocale } from '@/shared/lib/locale'
import { Button } from './button'

/** Switches between Vietnamese and English; the label is written in the other language so its readers find it. */
export function LanguageToggle() {
  const next = locale === 'vi' ? 'en' : 'vi'
  return (
    <Button
      variant="ghost"
      size="sm"
      aria-label={messages.language.switchTo}
      title={messages.language.switchTo}
      data-testid="language-toggle"
      onClick={() => setLocale(next)}
    >
      <Languages /> <span className="text-xs font-semibold uppercase">{locale}</span>
    </Button>
  )
}

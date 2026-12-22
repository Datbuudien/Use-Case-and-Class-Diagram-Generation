import type { ComponentProps } from 'react'
import { cn } from '@/shared/lib/utils'
import { Button } from './button'
import { Hint, type HintProps } from './hint'

export type IconButtonProps = Omit<ComponentProps<typeof Button>, 'aria-label' | 'asChild'> & {
  /** What the button does: its accessible name. */
  label: string
  /** Longer words for the tooltip, such as the shortcut; the label when absent. */
  hint?: string
  hintSide?: HintProps['side']
}

/**
 * A button that is only an icon: always named, always explained on hover and on focus. A pressed one (`aria-pressed`)
 * looks selected.
 */
export function IconButton({ label, hint, hintSide, className, ...props }: IconButtonProps) {
  return (
    <Hint label={hint ?? label} side={hintSide}>
      <Button
        type="button"
        variant="ghost"
        size="icon"
        aria-label={label}
        className={cn('aria-pressed:bg-accent aria-pressed:text-accent-foreground', className)}
        {...props}
      />
    </Hint>
  )
}

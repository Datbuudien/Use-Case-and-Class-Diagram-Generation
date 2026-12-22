import type { LucideIcon } from 'lucide-react'
import { cn } from '@/shared/lib/utils'

export type SegmentedOption<T extends string> = {
  value: T
  label: string
  icon?: LucideIcon
  /** Show only the icon; the label still names the option. */
  iconOnly?: boolean
  disabled?: boolean
  testId?: string
}

export type SegmentedProps<T extends string> = {
  /** What is being chosen, for assistive technology. */
  label: string
  value: T
  options: readonly SegmentedOption<T>[]
  onChange: (value: T) => void
  disabled?: boolean
  className?: string
}

/** A choice between a few options that are all worth seeing. Toggle buttons in a group: each one says if it is on. */
export function Segmented<T extends string>({
  label,
  value,
  options,
  onChange,
  disabled,
  className,
}: SegmentedProps<T>) {
  return (
    <div role="group" aria-label={label} className={cn('bg-secondary inline-flex rounded-lg p-0.5', className)}>
      {options.map(({ value: option, label: text, icon: Icon, iconOnly, disabled: unavailable, testId }) => (
        <button
          key={option}
          type="button"
          aria-pressed={option === value}
          aria-label={iconOnly ? text : undefined}
          title={iconOnly ? text : undefined}
          disabled={disabled || unavailable}
          data-testid={testId}
          onClick={() => onChange(option)}
          className={cn(
            'text-muted-foreground hover:text-foreground focus-visible:ring-ring inline-flex h-7 flex-1 items-center justify-center gap-1.5 rounded-md px-2.5 text-xs font-medium whitespace-nowrap transition-colors duration-150 outline-none focus-visible:ring-2 disabled:pointer-events-none disabled:opacity-50',
            option === value && 'bg-card text-foreground shadow-sm',
          )}
        >
          {Icon && <Icon aria-hidden className="size-3.5" />}
          {!iconOnly && text}
        </button>
      ))}
    </div>
  )
}

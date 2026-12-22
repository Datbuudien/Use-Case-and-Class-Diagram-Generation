import type { ComponentProps } from 'react'
import { cn } from '@/shared/lib/utils'

/**
 * The look of every data table: quiet column titles, thin rules, a hover that follows the eye along a row. It scrolls
 * sideways inside itself, so a wide table never widens the page.
 */
export function Table({ className, ...props }: ComponentProps<'table'>) {
  return (
    // Positioned, or the hidden titles of icon columns would escape the scrolling and widen the page after all.
    <div className="relative w-full overflow-x-auto">
      <table
        className={cn(
          'w-full border-collapse text-left text-sm tabular-nums',
          '[&_th]:text-muted-foreground [&_th]:px-3 [&_th]:py-2 [&_th]:text-xs [&_th]:font-medium [&_th]:whitespace-nowrap',
          '[&_td]:px-3 [&_td]:py-2.5 [&_td]:align-middle [&_thead]:border-b',
          '[&_tbody_tr]:hover:bg-muted/60 [&_tbody_tr]:border-b [&_tbody_tr]:transition-colors [&_tbody_tr:last-child]:border-0',
          className,
        )}
        {...props}
      />
    </div>
  )
}

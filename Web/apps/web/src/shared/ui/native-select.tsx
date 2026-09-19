import * as React from 'react'
import { cn } from 'cn'
import { ChevronDownIcon } from 'lucide-react'

/**
 * A plain `<select>` with the look of the other form controls. The Radix Select is used where a menu has to be
 * styled or grouped; this one is for short lists of choices inside a form, because the browser's own control needs
 * no portal, works with the keyboard everywhere, and can be driven by a test the way a user drives it.
 */
function NativeSelect({ className, children, ...props }: React.ComponentProps<'select'>) {
  return (
    <div className="relative inline-flex w-full items-center">
      <select
        data-slot="native-select"
        className={cn(
          'h-8 w-full appearance-none rounded-lg border border-input bg-transparent py-1 pr-7 pl-2.5 text-sm transition-colors outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 disabled:cursor-not-allowed disabled:opacity-50 dark:bg-input/30',
          className,
        )}
        {...props}
      >
        {children}
      </select>
      <ChevronDownIcon className="text-muted-foreground pointer-events-none absolute right-2 size-4" />
    </div>
  )
}

export { NativeSelect }

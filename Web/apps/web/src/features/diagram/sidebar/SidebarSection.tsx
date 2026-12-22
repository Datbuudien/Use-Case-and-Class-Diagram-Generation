import { ChevronRight } from 'lucide-react'
import type { ReactNode } from 'react'
import { useStoredFlag } from '@/shared/lib/use-stored-flag'

export type SidebarSectionProps = {
  title: string
  /** How many entries it holds, when that says something. */
  count?: number
  /** Where this browser remembers whether the section is folded. */
  storageKey: string
  children: ReactNode
}

/** One foldable group of the drawing tools. */
export function SidebarSection({ title, count, storageKey, children }: SidebarSectionProps) {
  const [open, setOpen] = useStoredFlag(storageKey, true)
  return (
    <details
      open={open}
      onToggle={(event) => {
        // The first event only reports the initial state.
        if (event.currentTarget.open !== open) setOpen(event.currentTarget.open)
      }}
      className="group/section border-b px-3 last:border-b-0"
    >
      <summary className="text-muted-foreground hover:text-foreground focus-visible:ring-ring -mx-1 flex h-9 cursor-pointer list-none items-center gap-1 rounded-md px-1 text-xs font-semibold outline-none select-none focus-visible:ring-2 [&::-webkit-details-marker]:hidden">
        <ChevronRight
          aria-hidden
          className="size-3.5 transition-transform duration-150 group-open/section:rotate-90 motion-reduce:transition-none"
        />
        {title}
        {count !== undefined && <span className="ml-auto font-normal tabular-nums">{count}</span>}
      </summary>
      <div className="pb-3">{children}</div>
    </details>
  )
}

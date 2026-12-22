import { XIcon } from 'lucide-react'
import { Dialog as DialogPrimitive } from 'radix-ui'
import type { ReactNode } from 'react'
import { messages } from '@/messages'
import { cn } from '@/shared/lib/utils'
import { Button } from './button'
import { DialogOverlay, DialogPortal } from './dialog'

const SIDES = {
  left: 'inset-y-0 left-0 h-full w-[min(20rem,88vw)] border-r data-open:slide-in-from-left data-closed:slide-out-to-left',
  right:
    'inset-y-0 right-0 h-full w-[min(24rem,94vw)] border-l data-open:slide-in-from-right data-closed:slide-out-to-right',
} as const

export type SheetProps = {
  open: boolean
  onOpenChange: (open: boolean) => void
  /** Names the sheet; shown as its heading. */
  title: string
  side?: keyof typeof SIDES
  children: ReactNode
  className?: string
}

/** A side panel over the page, for what has no room beside it on a small screen. A dialog: Escape and outside close it. */
export function Sheet({ open, onOpenChange, title, side = 'left', children, className }: SheetProps) {
  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPortal>
        <DialogOverlay />
        <DialogPrimitive.Content
          aria-describedby={undefined}
          className={cn(
            'bg-surface data-open:animate-in data-closed:animate-out fixed z-50 flex flex-col shadow-lg duration-200 outline-none motion-reduce:animate-none',
            SIDES[side],
            className,
          )}
        >
          <div className="flex h-12 shrink-0 items-center justify-between gap-2 border-b pr-2 pl-4">
            <DialogPrimitive.Title className="truncate text-sm font-semibold">{title}</DialogPrimitive.Title>
            <DialogPrimitive.Close asChild>
              <Button variant="ghost" size="icon" aria-label={messages.app.close}>
                <XIcon />
              </Button>
            </DialogPrimitive.Close>
          </div>
          <div className="flex min-h-0 flex-1 flex-col overflow-y-auto">{children}</div>
        </DialogPrimitive.Content>
      </DialogPortal>
    </DialogPrimitive.Root>
  )
}

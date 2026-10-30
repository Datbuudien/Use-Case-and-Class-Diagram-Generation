import { Workflow } from 'lucide-react'
import { cn } from '@/shared/lib/utils'
import { messages } from '@/messages/vi'

/** The product name with its mark, as it appears in every header and on the sign-in pages. */
export function BrandMark({ className, size = 'sm' }: { className?: string; size?: 'sm' | 'lg' }) {
  return (
    <span className={cn('flex items-center gap-2 font-semibold', size === 'lg' ? 'text-2xl' : 'text-base', className)}>
      <span
        aria-hidden
        className={cn(
          'from-brand-500 to-brand-800 grid place-items-center rounded-lg bg-gradient-to-br text-white shadow-sm',
          size === 'lg' ? 'size-10' : 'size-7',
        )}
      >
        <Workflow className={size === 'lg' ? 'size-5' : 'size-4'} />
      </span>
      {messages.app.title}
    </span>
  )
}

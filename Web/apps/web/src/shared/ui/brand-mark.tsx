import { messages } from '@/messages'
import { cn } from '@/shared/lib/utils'

/** The mark alone: two classifiers joined by a relation, drawn rather than loaded. */
export function BrandLogo({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 28 28" aria-hidden className={cn('size-7 shrink-0', className)}>
      <rect width="28" height="28" rx="7" className="fill-primary" />
      <g
        fill="none"
        strokeWidth="1.8"
        strokeLinejoin="round"
        strokeLinecap="round"
        className="stroke-primary-foreground"
      >
        <rect x="6" y="6" width="8" height="7" rx="1.5" />
        <path d="M6 8.8h8" />
        <ellipse cx="18" cy="19" rx="4.6" ry="3.2" />
        <path d="M10 13v3.5a2.5 2.5 0 0 0 2.5 2.5h.9" />
      </g>
    </svg>
  )
}

/** The product name with its mark, as it appears in every header and on the sign-in pages. */
export function BrandMark({ className, size = 'sm' }: { className?: string; size?: 'sm' | 'lg' }) {
  return (
    <span className={cn('flex items-center gap-2 font-semibold', size === 'lg' ? 'text-xl' : 'text-sm', className)}>
      <BrandLogo className={size === 'lg' ? 'size-9' : undefined} />
      {messages.app.title}
    </span>
  )
}

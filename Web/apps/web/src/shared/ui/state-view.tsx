import { CircleAlert, type LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from '@/shared/lib/utils'
import { messages } from '@/messages'
import { Button } from './button'
import { Spinner } from './spinner'

type StateProps = { className?: string; compact?: boolean }

const box = ({ className, compact }: StateProps) =>
  cn(
    'flex flex-col items-center justify-center gap-3 text-center',
    compact ? 'px-4 py-6' : 'rounded-xl border border-dashed px-6 py-12',
    className,
  )

export type EmptyStateProps = StateProps & {
  icon?: LucideIcon
  title: string
  description?: ReactNode
  /** What to do about it: usually one button. */
  children?: ReactNode
}

/** Nothing here yet: what would be here, and how to get it. */
export function EmptyState({ icon: Icon, title, description, children, ...state }: EmptyStateProps) {
  return (
    <div className={box(state)}>
      {Icon && (
        <span aria-hidden className="bg-secondary text-muted-foreground grid size-10 place-items-center rounded-lg">
          <Icon className="size-5" />
        </span>
      )}
      <div className="grid max-w-sm gap-1">
        <p className="text-sm font-medium">{title}</p>
        {description && <p className="text-muted-foreground text-sm">{description}</p>}
      </div>
      {children}
    </div>
  )
}

export type ErrorStateProps = StateProps & {
  title: string
  description?: ReactNode
  retryLabel?: string
  onRetry?: () => void
}

/** Something could not be loaded: which thing, and a way to ask again. */
export function ErrorState({ title, description, retryLabel, onRetry, ...state }: ErrorStateProps) {
  return (
    <div className={box(state)}>
      <CircleAlert aria-hidden className="text-destructive size-6" />
      <div role="alert" className="grid max-w-sm gap-1">
        <p className="text-sm font-medium">{title}</p>
        {description && <p className="text-muted-foreground text-sm">{description}</p>}
      </div>
      {onRetry && (
        <Button variant="outline" onClick={onRetry}>
          {retryLabel ?? messages.app.retry}
        </Button>
      )}
    </div>
  )
}

/** Something is on its way and its shape is not known: a spinner with words. */
export function LoadingState({ label, ...state }: StateProps & { label: string }) {
  return (
    <div role="status" className={cn(box({ ...state, compact: true }), 'text-muted-foreground text-sm')}>
      <Spinner className="size-5" />
      {label}
    </div>
  )
}

import { CircleAlert } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from '@/shared/lib/utils'

/** The error of a whole form (the server refused it), set apart from the fields with an icon and a tinted box. */
export function FormAlert({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <div
      role="alert"
      className={cn(
        'border-destructive/30 bg-destructive/8 text-destructive flex items-start gap-2 rounded-lg border px-3 py-2 text-sm',
        className,
      )}
    >
      <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
      <span>{children}</span>
    </div>
  )
}

/** The message under one field: a hint while the value is fine, the problem once it is not. */
export function FieldMessage({ id, error, hint }: { id: string; error?: string; hint?: string }) {
  const text = error ?? hint
  if (!text) return null
  return (
    <p id={id} className={cn('text-xs', error ? 'text-destructive' : 'text-muted-foreground')}>
      {text}
    </p>
  )
}

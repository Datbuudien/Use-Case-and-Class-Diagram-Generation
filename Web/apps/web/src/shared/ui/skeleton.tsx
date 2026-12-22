import type { ComponentProps } from 'react'
import { cn } from '@/shared/lib/utils'

/** The place of something still loading, in its size, so the page does not jump when it arrives. */
export function Skeleton({ className, ...props }: ComponentProps<'div'>) {
  return (
    <div
      aria-hidden
      data-slot="skeleton"
      className={cn('bg-foreground/8 animate-pulse rounded-md motion-reduce:animate-none', className)}
      {...props}
    />
  )
}

import { LoaderCircle } from 'lucide-react'
import { cn } from '@/shared/lib/utils'

/** Work in progress of unknown length. Decorative: whatever shows it says in words what is going on. */
export function Spinner({ className }: { className?: string }) {
  return <LoaderCircle aria-hidden className={cn('animate-spin motion-reduce:animate-none', className)} />
}

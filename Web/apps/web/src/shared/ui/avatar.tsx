import type { ComponentProps } from 'react'
import { cn } from '@/shared/lib/utils'

const SIZES = { sm: 'size-6 text-[10px]', md: 'size-7 text-[11px]', lg: 'size-8 text-xs' } as const

/** At most two letters, from the last two words of a name: a Vietnamese given name comes last. */
const lettersOf = (name: string): string =>
  name
    .split(/\s+/)
    .filter(Boolean)
    .slice(-2)
    .map((part) => part[0]?.toUpperCase() ?? '')
    .join('')

export type AvatarProps = Omit<ComponentProps<'span'>, 'children'> & {
  name: string
  /** Letters decided elsewhere, such as those everybody in a document has to see alike. */
  initials?: string
  size?: keyof typeof SIZES
}

/** Somebody's initials in a circle. It names nobody by itself: put the name next to it or in its `title`. */
export function Avatar({ name, initials, size = 'md', className, ...props }: AvatarProps) {
  return (
    <span
      data-slot="avatar"
      className={cn(
        'bg-accent text-accent-foreground inline-grid shrink-0 place-items-center rounded-full font-semibold select-none',
        SIZES[size],
        className,
      )}
      {...props}
    >
      {initials ?? lettersOf(name)}
    </span>
  )
}

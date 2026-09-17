import type { LintError } from '@uml/diagram-core'
import type { CSSProperties } from 'react'
import { messages } from '@/messages/vi'
import { cn } from '@/shared/lib/utils'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/shared/ui/tooltip'

export type LintBadgeProps = { problems: readonly LintError[]; className?: string; style?: CSSProperties }

/** Red counter on an element with lint errors; hovering lists them. Never part of an exported image. */
export function LintBadge({ problems, className, style }: LintBadgeProps) {
  if (problems.length === 0) return null
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span
          role="img"
          aria-label={messages.lint.badge(problems.length)}
          data-testid="lint-badge"
          style={style}
          className={cn(
            'export-exclude nodrag nopan pointer-events-auto absolute z-10 flex size-4 items-center justify-center rounded-full bg-destructive text-[10px] leading-none font-semibold text-white',
            className,
          )}
        >
          {problems.length}
        </span>
      </TooltipTrigger>
      <TooltipContent className="max-w-80">
        <ul className="flex flex-col gap-1">
          {problems.map((problem, index) => (
            <li key={index}>
              <span className="font-mono font-semibold">{problem.code}</span> — {problem.message}
            </li>
          ))}
        </ul>
      </TooltipContent>
    </Tooltip>
  )
}

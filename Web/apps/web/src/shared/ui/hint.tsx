import type { ReactElement } from 'react'
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from './tooltip'

export type HintProps = {
  /** What the control does, shown on hover and keyboard focus. */
  label: string
  /** One element taking a ref and props: a button, or a Radix trigger rendered `asChild` around one. */
  children: ReactElement
  side?: 'top' | 'bottom' | 'left' | 'right'
}

/**
 * The name of an icon-only control, in a tooltip. It does not name the control for assistive technology: the control
 * keeps its own `aria-label`. It brings its own provider, so a control using it works wherever it is rendered.
 */
export function Hint({ label, children, side = 'bottom' }: HintProps) {
  return (
    <TooltipProvider delayDuration={300}>
      <Tooltip>
        <TooltipTrigger asChild>{children}</TooltipTrigger>
        <TooltipContent side={side} sideOffset={6}>
          {label}
        </TooltipContent>
      </Tooltip>
    </TooltipProvider>
  )
}

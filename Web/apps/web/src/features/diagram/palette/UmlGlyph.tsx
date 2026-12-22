import type { DiagramType, RelationType } from '@uml/diagram-core'
import type { ReactNode } from 'react'
import { cn } from '@/shared/lib/utils'
import { edgeStyle, MARKER } from '../edges/edge-style'
import type { PaletteKind } from './palette-items'

const LINE = {
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 1.5,
  strokeLinecap: 'round',
  strokeLinejoin: 'round',
} as const

/** What each element looks like on the diagram, small: the notation is the icon. */
const ELEMENTS: Record<PaletteKind | 'system', ReactNode> = {
  actor: (
    <>
      <circle cx="12" cy="5" r="2.6" />
      <path d="M12 7.6v7M7 10.4h10M12 14.6 8 20.5M12 14.6l4 5.9" />
    </>
  ),
  usecase: <ellipse cx="12" cy="12" rx="9.5" ry="6" />,
  system: (
    <>
      <rect x="3" y="4" width="18" height="16" rx="1.5" />
      <path d="M6 7.8h6" />
    </>
  ),
  class: (
    <>
      <rect x="3.5" y="4" width="17" height="16" rx="1.5" />
      <path d="M3.5 9h17M3.5 14.5h17" />
    </>
  ),
  interface: (
    <>
      <rect x="3.5" y="4" width="17" height="16" rx="1.5" />
      <path d="M3.5 12h17M9.5 6.4 8 8l1.5 1.6M14.5 6.4 16 8l-1.5 1.6" />
    </>
  ),
  enum: (
    <>
      <rect x="3.5" y="4" width="17" height="16" rx="1.5" />
      <path d="M3.5 9h17M7 12.2h7M7 14.6h7M7 17h4" />
    </>
  ),
}

/** The UML symbol of an element. Decorative: the name of the element always stands next to it or names the control. */
export function ElementGlyph({ kind, className }: { kind: PaletteKind | 'system'; className?: string }) {
  return (
    <svg viewBox="0 0 24 24" aria-hidden className={cn('size-4 shrink-0', className)} style={LINE}>
      {ELEMENTS[kind]}
    </svg>
  )
}

/** The kind of a diagram, told by its most typical element. */
export function DiagramGlyph({ type, className }: { type: DiagramType; className?: string }) {
  return <ElementGlyph kind={type} className={className} />
}

/** A relation as it is drawn: the same dash and arrowheads the canvas uses, from left to right. */
export function RelationGlyph({
  diagram,
  type,
  className,
}: {
  diagram: DiagramType
  /** `auto` has no notation of its own: a plain dotted line. */
  type: RelationType | 'auto'
  className?: string
}) {
  const style = type === 'auto' ? { dashed: true } : edgeStyle(diagram, type)
  const { markerStart, markerEnd } = style
  const start = markerStart ? 13 : 2
  const end = markerEnd === MARKER.hollowTriangle ? 25 : 33
  return (
    <svg viewBox="0 0 36 12" aria-hidden className={cn('h-3 w-9 shrink-0', className)} style={LINE}>
      <path d={`M${start} 6H${end}`} strokeDasharray={type === 'auto' ? '0.1 4' : style.dashed ? '4 3' : undefined} />
      {markerStart && (
        <path d="M2 6l5.5-3.2L13 6 7.5 9.2Z" fill={markerStart === MARKER.filledDiamond ? 'currentColor' : 'none'} />
      )}
      {markerEnd === MARKER.hollowTriangle && <path d="M25 2v8l8.5-4Z" />}
      {markerEnd === MARKER.openArrow && <path d="M28.5 2.2 33.5 6l-5 3.8" />}
    </svg>
  )
}

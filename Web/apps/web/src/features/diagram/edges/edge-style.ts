import type { DiagramType, RelationType } from '@uml/diagram-core'

export const MARKER = {
  openArrow: 'uml-open-arrow',
  hollowTriangle: 'uml-hollow-triangle',
  hollowDiamond: 'uml-hollow-diamond',
  filledDiamond: 'uml-filled-diamond',
} as const

export type MarkerId = (typeof MARKER)[keyof typeof MARKER]

export type EdgeStyle = {
  dashed: boolean
  /** Drawn at the `from` end. */
  markerStart?: MarkerId
  /** Drawn at the `to` end. */
  markerEnd?: MarkerId
  stereotype?: string
}

const USE_CASE_STYLES: Record<string, EdgeStyle> = {
  association: { dashed: false },
  include: { dashed: true, markerEnd: MARKER.openArrow, stereotype: '«include»' },
  extend: { dashed: true, markerEnd: MARKER.openArrow, stereotype: '«extend»' },
  generalization: { dashed: false, markerEnd: MARKER.hollowTriangle },
}

const CLASS_STYLES: Record<string, EdgeStyle> = {
  association: { dashed: false },
  aggregation: { dashed: false, markerStart: MARKER.hollowDiamond },
  composition: { dashed: false, markerStart: MARKER.filledDiamond },
  inheritance: { dashed: false, markerEnd: MARKER.hollowTriangle },
  realization: { dashed: true, markerEnd: MARKER.hollowTriangle },
  dependency: { dashed: true, markerEnd: MARKER.openArrow },
}

export const edgeStyle = (diagram: DiagramType, relation: RelationType): EdgeStyle =>
  (diagram === 'usecase' ? USE_CASE_STYLES : CLASS_STYLES)[relation] ?? { dashed: false }

export type EdgeMarks = {
  /** Selected by this user. */
  selected: boolean
  /** Colour of a peer who has it selected. */
  peerColor?: string
  /** Written by a recent AI batch. */
  aiTouched?: boolean
  hasProblems: boolean
}

/**
 * Stroke colour and width of a relation. The user's own selection wins: it is what the next command acts on. Then a
 * peer's selection colour, then the AI mark, then the lint red: the collaboration marks say what is happening right
 * now, while the lint colour is also in the problems panel.
 *
 * <p>Everything goes through variables an image export resets (index.css, KI-024): `--uml-selection` and the widths
 * fall back to the plain relation, and `--uml-collab-stroke` is only defined while capturing, so an exported diagram
 * never shows who was clicking at the time.
 */
export const edgeStroke = ({ selected, peerColor, aiTouched, hasProblems }: EdgeMarks) => {
  if (selected) return { stroke: 'var(--uml-selection)', strokeWidth: 'var(--uml-selection-edge-width)' }
  const marked = { strokeWidth: 'var(--uml-edge-selected-width)' }
  if (peerColor !== undefined) return { ...marked, stroke: `var(--uml-collab-stroke, ${peerColor})` }
  if (aiTouched === true) return { ...marked, stroke: 'var(--uml-collab-stroke, var(--uml-ai-highlight))' }
  return {
    stroke: hasProblems ? 'var(--uml-edge-lint-stroke)' : 'var(--uml-edge-stroke)',
    strokeWidth: 'var(--uml-edge-width)',
  }
}

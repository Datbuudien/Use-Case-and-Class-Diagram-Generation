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

import type { ActorKind, ClassifierNodeSnapshot, DiagramType, RelationType } from '@uml/diagram-core'
import type { Edge, Node } from '@xyflow/react'

export type ActorFlowNode = Node<{ name: string; kind: ActorKind }, 'actor'>
export type UseCaseFlowNode = Node<
  {
    name: string
    description: string
    /** Not entirely inside a boundary frame the user sized by hand (see canvas/to-flow.ts placeBoundary). */
    outsideFrame?: boolean
  },
  'usecase'
>
export type SystemFlowNode = Node<
  {
    name: string
    /** The user gave the frame its size; otherwise it fits the use cases. */
    custom: boolean
    /** How many use cases are not inside a custom frame. */
    outside: number
  },
  'system'
>
export type ClassFlowNode = Node<{ classifier: ClassifierNodeSnapshot }, 'classifier'>
export type UmlFlowNode = ActorFlowNode | UseCaseFlowNode | SystemFlowNode | ClassFlowNode

export type UmlEdgeData = {
  diagram: DiagramType
  relation: RelationType
  label?: string
  condition?: string
  fromMultiplicity?: string
  toMultiplicity?: string
  /** Signed offset among edges joining the same two nodes (0 when alone). */
  offset: number
  /** Where the edge is pinned on the outline of its source / target (canvas/geometry.ts); floating when absent. */
  fromAnchor?: number
  toAnchor?: number
  /** Colour of the peer who has this edge selected, when someone else has (see canvas/decorate.ts). */
  peerColor?: string
  /** Whether a recent AI batch wrote this edge. */
  aiTouched?: boolean
}

export type UmlFlowEdge = Edge<UmlEdgeData, 'uml'>

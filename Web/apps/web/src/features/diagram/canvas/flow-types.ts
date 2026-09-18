import type { ActorKind, ClassifierNodeSnapshot, DiagramType, RelationType } from '@uml/diagram-core'
import type { Edge, Node } from '@xyflow/react'

export type ActorFlowNode = Node<{ name: string; kind: ActorKind }, 'actor'>
export type UseCaseFlowNode = Node<{ name: string; description: string }, 'usecase'>
export type SystemFlowNode = Node<{ name: string }, 'system'>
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
  /** Colour of the peer who has this edge selected, when someone else has (see canvas/decorate.ts). */
  peerColor?: string
  /** Whether a recent AI batch wrote this edge. */
  aiTouched?: boolean
}

export type UmlFlowEdge = Edge<UmlEdgeData, 'uml'>

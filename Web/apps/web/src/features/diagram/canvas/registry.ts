// Declared once at module level: new objects on every render would remount all nodes and edges.
import type { EdgeTypes, NodeTypes } from '@xyflow/react'
import { UmlEdge } from '../edges/UmlEdge'
import { ActorNode } from '../nodes/ActorNode'
import { ClassNode } from '../nodes/ClassNode'
import { SystemBoundaryNode } from '../nodes/SystemBoundaryNode'
import { UseCaseNode } from '../nodes/UseCaseNode'

export const nodeTypes = {
  actor: ActorNode,
  usecase: UseCaseNode,
  system: SystemBoundaryNode,
  classifier: ClassNode,
} satisfies NodeTypes

export const edgeTypes = { uml: UmlEdge } satisfies EdgeTypes

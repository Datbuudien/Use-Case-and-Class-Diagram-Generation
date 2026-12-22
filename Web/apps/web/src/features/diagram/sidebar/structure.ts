import type { DiagramSnapshot, NodeSnapshot } from '@uml/diagram-core'

export type StructureKind = 'system' | 'actor' | 'usecase' | 'class' | 'interface' | 'enum'

export type StructureGroup = { kind: StructureKind; nodes: NodeSnapshot[] }

/** In the order a reader looks for them; a use case diagram never holds the last three, nor a class one the first. */
const ORDER: readonly StructureKind[] = ['system', 'actor', 'usecase', 'class', 'interface', 'enum']

export const kindOf = (node: NodeSnapshot): StructureKind =>
  node.nodeType === 'classifier' ? node.kind : node.nodeType

/** The elements of a diagram by kind, each kind sorted by name; kinds with no element are left out. */
export function groupElements(snapshot: DiagramSnapshot): StructureGroup[] {
  return ORDER.flatMap((kind) => {
    const nodes = snapshot.nodes
      .filter((node) => kindOf(node) === kind)
      .sort((a, b) => a.name.localeCompare(b.name, 'vi', { numeric: true }))
    return nodes.length > 0 ? [{ kind, nodes }] : []
  })
}

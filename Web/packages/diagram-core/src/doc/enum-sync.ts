// Lint requires both directions: an attribute typed with an enum needs a dependency class → enum, and a dependency
// towards an enum needs such an attribute. Attributes are the source of truth; dependency edges towards enums are
// derived from them at the end of every class-diagram command, inside the same transaction.
import { attachMap, childMap, readString, type DiagramParts, type YRecord } from './doc-schema'
import { positionAfter, sortPositioned } from './keys'

/** Deterministic key so two clients adding the same dependency concurrently converge on one edge. */
export const dependencyKey = (classKey: string, enumKey: string): string => `dep:${classKey}:${enumKey}`

type Classifier = { key: string; pos: string; kind: string; name: string; attributeTypes: string[] }

const readClassifiers = (parts: DiagramParts): Classifier[] => {
  const classifiers: Classifier[] = []
  parts.nodes.forEach((node, key) => {
    if (readString(node, 'nodeType') !== 'classifier') return
    const attributeTypes: string[] = []
    childMap<YRecord>(node, 'attributes')?.forEach((attribute) => {
      const type = readString(attribute, 'type')
      if (type !== undefined) attributeTypes.push(type)
    })
    classifiers.push({
      key,
      pos: readString(node, 'pos') ?? '',
      kind: readString(node, 'kind') ?? '',
      name: readString(node, 'name') ?? '',
      attributeTypes,
    })
  })
  return sortPositioned(classifiers)
}

export function reconcileEnumDependencies(parts: DiagramParts): void {
  if (parts.type !== 'class') return
  const classifiers = readClassifiers(parts)
  const kindByKey = new Map(classifiers.map((classifier) => [classifier.key, classifier.kind]))
  // Same rule as lint: when two enums share a name, the last one wins.
  const enumKeyByName = new Map(classifiers.filter((c) => c.kind === 'enum').map((c) => [c.name, c.key]))

  const required = new Map<string, [from: string, to: string]>()
  for (const classifier of classifiers) {
    for (const type of classifier.attributeTypes) {
      const enumKey = enumKeyByName.get(type)
      if (enumKey !== undefined && enumKey !== classifier.key) {
        required.set(dependencyKey(classifier.key, enumKey), [classifier.key, enumKey])
      }
    }
  }

  // Keep one edge per required pair (the deterministic key first), delete the others.
  const present = new Set<string>()
  const edges: [string, YRecord][] = []
  parts.edges.forEach((edge, key) => edges.push([key, edge]))
  edges.sort(([a], [b]) => Number(!a.startsWith('dep:')) - Number(!b.startsWith('dep:')) || (a < b ? -1 : 1))
  for (const [key, edge] of edges) {
    const from = readString(edge, 'from') ?? ''
    const to = readString(edge, 'to') ?? ''
    if (readString(edge, 'type') !== 'dependency' || !kindByKey.has(from)) continue
    if (kindByKey.get(to) !== 'enum') {
      // A derived edge loses its reason to exist when its target stops being an enum.
      if (key.startsWith('dep:')) {
        parts.edges.delete(key)
        parts.layout.delete(key)
      }
      continue
    }
    const pair = dependencyKey(from, to)
    if (required.has(pair) && !present.has(pair)) present.add(pair)
    else {
      parts.edges.delete(key)
      parts.layout.delete(key)
    }
  }

  const positions: string[] = []
  parts.edges.forEach((edge) => positions.push(readString(edge, 'pos') ?? ''))
  for (const [key, [from, to]] of required) {
    if (present.has(key)) continue
    const pos = positionAfter(positions)
    positions.push(pos)
    const edge = attachMap(parts.edges, key)
    edge.set('type', 'dependency')
    edge.set('from', from)
    edge.set('to', to)
    edge.set('pos', pos)
  }
}

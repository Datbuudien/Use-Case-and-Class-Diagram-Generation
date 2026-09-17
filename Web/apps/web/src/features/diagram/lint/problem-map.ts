// Lint of a diagram snapshot, with every error mapped back to the document keys it is about.
// Lint paths use IR ids (`class.classes[c3].attributes[total]`), schema errors use indexes (`class.classes[2].name`);
// both resolve through the `idToKey` of the export the lint ran on.
import {
  lintDiagram,
  snapshotToIr,
  type DiagramSnapshot,
  type ExportedDiagram,
  type LintError,
} from '@uml/diagram-core'

export type ProblemTarget = { kind: 'node' | 'edge'; key: string }

export type Problem = {
  id: string
  error: LintError
  /** Canvas elements the error is about; empty for diagram-level errors. */
  targets: ProblemTarget[]
  /** A relation whose endpoint no longer exists: it is not drawn, so it can only be deleted from the panel. */
  danglingEdgeKey?: string
}

export type LintReport = {
  problems: readonly Problem[]
  /** Errors per node or edge key, for the marks on the canvas. */
  byKey: ReadonlyMap<string, readonly LintError[]>
}

export const EMPTY_REPORT: LintReport = { problems: [], byKey: new Map() }

const PATH = /^(?:usecase|class)\.(\w+)(?:\[([^\]]*)\])?/
const CYCLE = /cycle at (\S+)$/
const MULTI_EDGE_LABEL = /^multiple (\w+) edges (\S+)->(\S+) need distinct labels$/

function idsByCollection(exported: ExportedDiagram): Record<string, readonly string[]> {
  const shared = {
    relations: exported.ir.relations.map((relation) => relation.id),
    constraints: exported.ir.constraints.map((constraint) => constraint.id),
  }
  return exported.type === 'usecase'
    ? {
        ...shared,
        actors: exported.ir.actors.map((actor) => actor.id),
        useCases: exported.ir.useCases.map((useCase) => useCase.id),
      }
    : { ...shared, classes: exported.ir.classes.map((classifier) => classifier.id) }
}

/** Resolves one lint error to the canvas elements it concerns. */
function targetsOf(error: LintError, snapshot: DiagramSnapshot, exported: ExportedDiagram): ProblemTarget[] {
  const nodeKeys = new Set(snapshot.nodes.map((node) => node.key))
  const keyOf = (id: string | undefined) => (id === undefined ? undefined : exported.idToKey[id])
  const elementTarget = (key: string | undefined): ProblemTarget[] => {
    if (key === undefined) return []
    if (nodeKeys.has(key)) return [{ kind: 'node', key }]
    if (snapshot.edges.some((edge) => edge.key === key)) return [{ kind: 'edge', key }]
    const constraint = snapshot.constraints.find((candidate) => candidate.key === key)
    // A constraint is not drawn: point at the element it constrains, when that element still exists.
    return constraint ? elementTarget(constraint.target) : []
  }

  const match = PATH.exec(error.path)
  if (!match) return []
  const [, collection = '', element] = match

  if (collection === 'system') {
    const system = snapshot.nodes.find((node) => node.nodeType === 'system')
    return system ? [{ kind: 'node', key: system.key }] : []
  }
  if (element === undefined) {
    // Collection-level errors name their elements in the message only.
    const cycle = CYCLE.exec(error.message)
    if (error.code === 'cycle' && cycle) return elementTarget(keyOf(cycle[1]))
    const multi = MULTI_EDGE_LABEL.exec(error.message)
    if (error.code === 'multi-edge-label' && multi) {
      const [, type, from, to] = multi
      return exported.ir.relations
        .filter((relation) => relation.type === type && relation.from === from && relation.to === to)
        .flatMap((relation) => elementTarget(keyOf(relation.id)))
    }
    return []
  }
  const id = error.code === 'schema' ? idsByCollection(exported)[collection]?.[Number(element)] : element
  return elementTarget(keyOf(id))
}

/** Maps lint errors of an export back to document keys. */
export function mapProblems(
  snapshot: DiagramSnapshot,
  exported: ExportedDiagram,
  errors: readonly LintError[],
): LintReport {
  const nodeKeys = new Set(snapshot.nodes.map((node) => node.key))
  const drawable = (key: string) => {
    const edge = snapshot.edges.find((candidate) => candidate.key === key)
    return edge === undefined || (nodeKeys.has(edge.from) && nodeKeys.has(edge.to))
  }
  const byKey = new Map<string, LintError[]>()
  const problems = errors.map((error, index): Problem => {
    const all = targetsOf(error, snapshot, exported)
    const targets = all.filter((target) => drawable(target.key))
    for (const { key } of targets) byKey.set(key, [...(byKey.get(key) ?? []), error])
    const dangling =
      error.code === 'missing-endpoint'
        ? all.find((target) => target.kind === 'edge' && !drawable(target.key))
        : undefined
    return {
      id: `${index}:${error.code}:${error.path}`,
      error,
      targets,
      ...(dangling && { danglingEdgeKey: dangling.key }),
    }
  })
  return { problems, byKey }
}

export function lintSnapshot(snapshot: DiagramSnapshot): LintReport {
  const exported = snapshotToIr(snapshot)
  return mapProblems(snapshot, exported, lintDiagram(exported.type, exported.ir))
}

// Rule-for-rule port of lint.py. Same error codes, same path format, same traversal order.
// `size-mismatch` is a dataset-level check and is intentionally not ported.
import { type z } from 'zod'
import { CAMEL, MULTIPLICITY_RELATIONS, PRIMITIVES, UPPER } from './constants'
import { ClassDiagram, type Classifier, UseCaseDiagram } from './schema'

export type LintError = { code: string; path: string; message: string }
export type DiagramType = 'usecase' | 'class'

const formatPath = (prefix: DiagramType, path: ReadonlyArray<PropertyKey>): string =>
  path.reduce<string>((acc, part) => (typeof part === 'number' ? `${acc}[${part}]` : `${acc}.${String(part)}`), prefix)

/** Pydantic reports one error per forbidden extra key with the key in the location; zod groups them — expand. */
const schemaErrors = (prefix: DiagramType, error: z.ZodError): LintError[] =>
  error.issues.flatMap((issue) =>
    issue.code === 'unrecognized_keys'
      ? issue.keys.map((key) => ({
          code: 'schema',
          path: formatPath(prefix, [...issue.path, key]),
          message: 'Extra inputs are not permitted',
        }))
      : [{ code: 'schema', path: formatPath(prefix, issue.path), message: issue.message }],
  )

const norm = (name: string) => name.trim().toLowerCase()
const isSet = (value: unknown) => value !== undefined && value !== null

/**
 * Python `cyc(n, seen, par)`: true when a cycle is reachable from `node`,
 * not only when `node` itself lies on the cycle.
 */
const reachesCycle = (
  node: string,
  seen: ReadonlySet<string>,
  parents: ReadonlyMap<string, readonly string[]>,
): boolean =>
  seen.has(node) || (parents.get(node) ?? []).some((next) => reachesCycle(next, new Set([...seen, node]), parents))

const escapeRegExp = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

/** Python `re.search(rf"\b{re.escape(word)}\b", text)` with Unicode-aware word characters. */
const mentionsWord = (text: string, word: string) =>
  new RegExp(`(?<![\\p{L}\\p{N}_])${escapeRegExp(word)}(?![\\p{L}\\p{N}_])`, 'u').test(text)

const collector = () => {
  const errors: LintError[] = []
  const report = (code: string, path: string, message: string) => {
    errors.push({ code, path, message })
  }
  return { errors, report }
}

export function lintUseCase(input: unknown): LintError[] {
  const parsed = UseCaseDiagram.safeParse(input)
  if (!parsed.success) return schemaErrors('usecase', parsed.error)
  const u = parsed.data
  const { errors, report } = collector()

  const ids = new Map<string, 'actor' | 'uc'>()
  const names = new Map<string, string>()
  for (const actor of u.actors) {
    const p = `usecase.actors[${actor.id}]`
    if (ids.has(actor.id)) report('dup-id', p, 'duplicate actor id')
    if (names.has(norm(actor.name))) report('dup-name', p, `name clashes with ${names.get(norm(actor.name))}`)
    ids.set(actor.id, 'actor')
    names.set(norm(actor.name), actor.id)
  }
  for (const useCase of u.useCases) {
    const p = `usecase.useCases[${useCase.id}]`
    if (ids.has(useCase.id)) report('dup-id', p, 'duplicate use case id')
    if (names.has(norm(useCase.name))) report('dup-name', p, `name clashes with ${names.get(norm(useCase.name))}`)
    ids.set(useCase.id, 'uc')
    names.set(norm(useCase.name), useCase.id)
  }

  const relationIds = new Set<string>()
  const triples = new Map<string, string>()
  for (const r of u.relations) {
    const p = `usecase.relations[${r.id}]`
    if (relationIds.has(r.id)) report('dup-id', p, 'duplicate relation id')
    relationIds.add(r.id)
    const from = ids.get(r.from)
    const to = ids.get(r.to)
    if (!from || !to) {
      report('missing-endpoint', p, `${r.from} -> ${r.to}`)
      continue
    }
    if (r.from === r.to) report('self-relation', p, 'from == to')
    const key = JSON.stringify([r.type, r.from, r.to])
    if (triples.has(key)) report('dup-relation', p, `same as ${triples.get(key)}`)
    triples.set(key, r.id)
    const joinsActorAndUseCase = (from === 'actor' && to === 'uc') || (from === 'uc' && to === 'actor')
    if (r.type === 'association' && !joinsActorAndUseCase) {
      report('assoc-endpoints', p, 'association must join an actor and a use case')
    }
    if ((r.type === 'include' || r.type === 'extend') && !(from === 'uc' && to === 'uc')) {
      report('uc-only', p, `${r.type} must join two use cases`)
    }
    if (r.type === 'extend' && !(r.condition ?? '').trim()) report('extend-condition', p, 'extend requires condition')
    if (r.type !== 'extend' && isSet(r.condition)) report('condition-misuse', p, 'condition only on extend')
    if (r.type === 'generalization' && from !== to) {
      report('generalization-kind', p, 'generalization must join same kinds')
    }
  }

  // Reachability from an actor: association seeds, then include/extend in both directions until stable.
  const linked = new Set<string>()
  for (const r of u.relations) {
    if (r.type === 'association') linked.add(ids.get(r.to) === 'uc' ? r.to : r.from)
  }
  let changed = true
  while (changed) {
    changed = false
    for (const r of u.relations) {
      if (r.type !== 'include' && r.type !== 'extend') continue
      for (const [a, b] of [
        [r.from, r.to],
        [r.to, r.from],
      ] as const) {
        if (linked.has(a) && !linked.has(b)) {
          linked.add(b)
          changed = true
        }
      }
    }
  }
  for (const useCase of u.useCases) {
    if (!linked.has(useCase.id)) {
      report('orphan-usecase', `usecase.useCases[${useCase.id}]`, 'not reachable from any actor')
    }
  }

  const generalizationParents = new Map<string, string[]>()
  for (const r of u.relations) {
    if (r.type === 'generalization')
      generalizationParents.set(r.from, [...(generalizationParents.get(r.from) ?? []), r.to])
  }
  for (const node of generalizationParents.keys()) {
    if (reachesCycle(node, new Set(), generalizationParents)) {
      report('cycle', 'usecase.relations', `generalization cycle at ${node}`)
    }
  }

  const constraintIds = new Set<string>()
  for (const k of u.constraints) {
    const p = `usecase.constraints[${k.id}]`
    if (constraintIds.has(k.id)) report('dup-id', p, 'duplicate constraint id')
    constraintIds.add(k.id)
    if (!ids.has(k.target) && !relationIds.has(k.target)) report('missing-target', p, k.target)
  }

  return errors
}

export function lintClass(input: unknown): LintError[] {
  const parsed = ClassDiagram.safeParse(input)
  if (!parsed.success) return schemaErrors('class', parsed.error)
  const c = parsed.data
  const { errors, report } = collector()

  const classesById = new Map<string, Classifier>()
  const namesSeen = new Map<string, string>()
  for (const k of c.classes) {
    const p = `class.classes[${k.id}]`
    if (classesById.has(k.id)) report('dup-id', p, 'duplicate class id')
    if (namesSeen.has(norm(k.name))) report('dup-name', p, `name clashes with ${namesSeen.get(norm(k.name))}`)
    classesById.set(k.id, k)
    namesSeen.set(norm(k.name), k.id)
  }
  const classNames = new Set(c.classes.map((k) => k.name))
  const enumIdByName = new Map<string, string>()
  for (const k of c.classes) if (k.kind === 'enum') enumIdByName.set(k.name, k.id)
  const typeKnown = (type: string) => {
    const inner = type.startsWith('List<') ? type.slice(5, -1) : type
    return PRIMITIVES.has(inner) || classNames.has(inner)
  }

  for (const k of c.classes) {
    const p = `class.classes[${k.id}]`
    if (k.kind === 'enum') {
      if (k.attributes.length > 0 || k.methods.length > 0 || !k.literals?.length) {
        report('enum-shape', p, 'enum has only literals (at least one)')
      }
      if (k.isAbstract) report('enum-abstract', p, 'enum cannot be abstract')
      const literals = k.literals ?? []
      if (new Set(literals).size !== literals.length) report('dup-literal', p, 'duplicate literal')
      for (const literal of literals) {
        if (!UPPER.test(literal)) report('naming', `${p}.literals[${literal}]`, 'literal must be UPPER_SNAKE_CASE')
      }
    } else if (isSet(k.literals)) {
      report('literals-misuse', p, 'literals only on enum')
    }
    if (k.kind === 'interface' && (k.attributes.length > 0 || !k.isAbstract)) {
      report('interface-shape', p, 'interface: no attributes, isAbstract=true')
    }

    const derivations = c.constraints.filter((q) => q.category === 'derivation' && q.target === k.id).map((q) => q.text)
    const attributeNames = new Set<string>()
    for (const a of k.attributes) {
      const ap = `${p}.attributes[${a.name}]`
      if (attributeNames.has(a.name)) report('dup-member', ap, 'duplicate attribute')
      attributeNames.add(a.name)
      if (!typeKnown(a.type)) report('unknown-type', ap, `type ${a.type} is not a primitive or a class in this diagram`)
      if (a.isStatic) {
        if (!UPPER.test(a.name)) report('naming', ap, 'static attribute must be UPPER_SNAKE_CASE')
        if (!isSet(a.defaultValue)) report('static-default', ap, 'static attribute needs defaultValue')
      } else {
        if (!CAMEL.test(a.name)) report('naming', ap, 'attribute must be camelCase')
        if (isSet(a.defaultValue)) report('default-misuse', ap, 'defaultValue only on static attributes')
      }
      if (a.isDerived && !derivations.some((text) => mentionsWord(text, a.name))) {
        report('derived-undefined', ap, 'isDerived attribute needs a derivation constraint on its class that names it')
      }
      const enumId = enumIdByName.get(a.type)
      if (enumId !== undefined) {
        const backed = c.relations.some((r) => r.type === 'dependency' && r.from === k.id && r.to === enumId)
        if (!backed) report('enum-dependency', ap, `enum attribute needs dependency ${k.id} -> ${enumId}`)
      }
    }

    const signatures = new Set<string>()
    for (const m of k.methods) {
      const mp = `${p}.methods[${m.name}]`
      if (m.returnType !== 'void' && !typeKnown(m.returnType)) report('unknown-type', mp, `returnType ${m.returnType}`)
      const paramNames = new Set<string>()
      for (const q of m.params) {
        if (paramNames.has(q.name)) report('dup-member', mp, `duplicate param ${q.name}`)
        paramNames.add(q.name)
        if (!typeKnown(q.type)) report('unknown-type', mp, `param ${q.name}: ${q.type}`)
      }
      const signature = JSON.stringify([m.name, m.params.map((q) => q.type)])
      if (signatures.has(signature)) report('dup-member', mp, 'duplicate method signature')
      signatures.add(signature)
    }
  }

  const relationIds = new Set<string>()
  const labelsByEdge = new Map<string, { from: string; to: string; type: string; labels: (string | null)[] }>()
  for (const r of c.relations) {
    const p = `class.relations[${r.id}]`
    if (relationIds.has(r.id)) report('dup-id', p, 'duplicate relation id')
    relationIds.add(r.id)
    const source = classesById.get(r.from)
    const target = classesById.get(r.to)
    if (!source || !target) {
      report('missing-endpoint', p, `${r.from} -> ${r.to}`)
      continue
    }
    if (r.from === r.to) report('self-relation', p, 'from == to')
    const hasMultiplicity = isSet(r.fromMultiplicity) || isSet(r.toMultiplicity)
    if (MULTIPLICITY_RELATIONS.has(r.type)) {
      if (!isSet(r.fromMultiplicity) || !isSet(r.toMultiplicity)) {
        report('multiplicity-required', p, 'both ends need multiplicity')
      }
      if (r.type === 'composition' && r.fromMultiplicity !== '1' && r.fromMultiplicity !== '0..1') {
        report('composition-whole', p, 'whole side must be 1 or 0..1')
      }
      if (source.kind === 'enum' || target.kind === 'enum') {
        report('enum-relation', p, `enum cannot take part in ${r.type}`)
      }
    } else if (hasMultiplicity) {
      report('multiplicity-forbidden', p, `${r.type} must not have multiplicity`)
    }
    if (r.type === 'realization') {
      if (target.kind !== 'interface') report('realization-target', p, 'target must be an interface')
      if (source.kind !== 'class') report('realization-source', p, 'source must be a class')
    }
    if (r.type === 'inheritance' && (source.kind !== target.kind || source.kind === 'enum')) {
      report('inheritance-kind', p, 'class->class or interface->interface only')
    }
    if (r.type === 'dependency' && target.kind === 'enum' && !source.attributes.some((a) => a.type === target.name)) {
      report('enum-dependency', p, 'dependency to an enum must be backed by an attribute of that type')
    }
    const key = JSON.stringify([r.from, r.to, r.type])
    const entry = labelsByEdge.get(key) ?? { from: r.from, to: r.to, type: r.type, labels: [] }
    entry.labels.push(r.label ?? null)
    labelsByEdge.set(key, entry)
  }
  for (const { from, to, type, labels } of labelsByEdge.values()) {
    if (labels.length > 1 && (labels.includes(null) || new Set(labels).size !== labels.length)) {
      report('multi-edge-label', 'class.relations', `multiple ${type} edges ${from}->${to} need distinct labels`)
    }
  }

  const inheritanceParents = new Map<string, string[]>()
  for (const r of c.relations) {
    if (r.type === 'inheritance') inheritanceParents.set(r.from, [...(inheritanceParents.get(r.from) ?? []), r.to])
  }
  for (const node of inheritanceParents.keys()) {
    if (reachesCycle(node, new Set(), inheritanceParents)) {
      report('cycle', 'class.relations', `inheritance cycle at ${node}`)
    }
  }

  const constraintIds = new Set<string>()
  for (const k of c.constraints) {
    const p = `class.constraints[${k.id}]`
    if (constraintIds.has(k.id)) report('dup-id', p, 'duplicate constraint id')
    constraintIds.add(k.id)
    if (!classesById.has(k.target) && !relationIds.has(k.target)) report('missing-target', p, k.target)
  }

  return errors
}

export const lintDiagram = (type: DiagramType, input: unknown): LintError[] =>
  type === 'usecase' ? lintUseCase(input) : lintClass(input)

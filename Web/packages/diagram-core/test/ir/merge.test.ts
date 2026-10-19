// applyIr `merge`: an edited copy of an export goes back into the document it came from. What the edit did not touch
// must come out byte-for-byte the same — keys, member keys, layout — and must not even be written, since every write
// reaches every client and marks the element as AI-changed.
import { describe, expect, it } from 'vitest'
import type * as Y from 'yjs'
import {
  addClassifier,
  addConstraint,
  addUseCase,
  applyIr,
  connect,
  exportDiagram,
  getDiagram,
  readDiagramSnapshot,
  writeLayout,
  type ApplyIrResult,
  type ClassDiagram,
  type DiagramSnapshot,
  type IdToKey,
  type UseCaseDiagram,
} from '../../src'
import { docFromSample, loadSamples } from '../helpers/samples'

const samples = loadSamples()

type Edited<T> = { ir: T; deletedIds: string[] }

/** Every node gets a distinct position, as if a person had arranged the diagram. */
function arrange(doc: Y.Doc, diagramId: string) {
  const layout = Object.fromEntries(
    readDiagramSnapshot(doc, diagramId).nodes.map((node, index) => [
      node.key,
      { x: 40 + index * 37, y: 25 + index * 53, w: 120 + index, h: 60 + index },
    ]),
  )
  writeLayout(doc, diagramId, layout)
}

/** Keys of the elements written by `run`, per collection, read from the Yjs events rather than from applyIr. */
function writtenKeys(doc: Y.Doc, diagramId: string, run: () => ApplyIrResult) {
  const parts = getDiagram(doc, diagramId)
  const touched = {
    nodes: new Set<string>(),
    edges: new Set<string>(),
    constraints: new Set<string>(),
    layout: new Set<string>(),
  }
  const off = (Object.keys(touched) as (keyof typeof touched)[]).map((name) => {
    const collection = parts[name]
    const listener = (events: Y.YEvent<Y.Map<unknown>>[]) => {
      for (const event of events) {
        if (event.path.length > 0) touched[name].add(String(event.path[0]))
        else for (const key of event.changes.keys.keys()) touched[name].add(key)
      }
    }
    collection.observeDeep(listener)
    return () => collection.unobserveDeep(listener)
  })
  const result = run()
  off.forEach((stop) => stop())
  return { result, touched }
}

const sorted = (keys: Iterable<string>) => [...keys].sort()

/** Ids whose element is new or differs from the original, by comparing the two IRs (ids are kept by the edit). */
function changedIds<T extends { id: string }>(before: readonly T[], after: readonly T[]) {
  const previous = new Map(before.map((item) => [item.id, JSON.stringify(item)]))
  return {
    added: after.filter((item) => !previous.has(item.id)).map((item) => item.id),
    updated: after
      .filter((item) => previous.has(item.id) && previous.get(item.id) !== JSON.stringify(item))
      .map((item) => item.id),
  }
}

const referencesType = (type: string, name: string) => type === name || type === `List<${name}>`

/** Renames the first class, adds an attribute to another and deletes one relation (with the constraints on it). */
function editClass(ir: ClassDiagram): Edited<ClassDiagram> {
  const edited = structuredClone(ir)
  const renamed = edited.classes[0]!
  const oldName = renamed.name
  const newName = `Renamed${oldName}`
  renamed.name = newName
  const retype = (type: string) => (referencesType(type, oldName) ? type.replace(oldName, newName) : type)
  for (const classifier of edited.classes) {
    for (const attribute of classifier.attributes) attribute.type = retype(attribute.type)
    for (const method of classifier.methods) {
      method.returnType = retype(method.returnType)
      for (const param of method.params) param.type = retype(param.type)
    }
  }

  const host = [...edited.classes].reverse().find((classifier) => classifier.kind === 'class')!
  host.attributes.push({ name: 'auditNote', type: 'String', visibility: 'private' })

  const relation = edited.relations.findLast((item) => item.type !== 'dependency') ?? edited.relations.at(-1)!
  edited.relations = edited.relations.filter((item) => item !== relation)
  const goneConstraints = edited.constraints.filter((constraint) => constraint.target === relation.id)
  edited.constraints = edited.constraints.filter((constraint) => constraint.target !== relation.id)
  return { ir: edited, deletedIds: [relation.id, ...goneConstraints.map((constraint) => constraint.id)] }
}

/** Renames the first use case, adds one reached from the first actor and deletes one relation. */
function editUseCase(ir: UseCaseDiagram): Edited<UseCaseDiagram> {
  const edited = structuredClone(ir)
  edited.useCases[0]!.name = `Renamed ${edited.useCases[0]!.name}`
  edited.useCases.push({ id: 'uc99', name: 'Export audit trail', description: 'Downloads the audit trail as a file.' })
  const relation = edited.relations.at(-1)!
  edited.relations = edited.relations.filter((item) => item !== relation)
  edited.relations.push({ id: 'r99', type: 'association', from: edited.actors[0]!.id, to: 'uc99' })
  const goneConstraints = edited.constraints.filter((constraint) => constraint.target === relation.id)
  edited.constraints = edited.constraints.filter((constraint) => constraint.target !== relation.id)
  return { ir: edited, deletedIds: [relation.id, ...goneConstraints.map((constraint) => constraint.id)] }
}

type MemberKeys = Map<string, { attributes: string[]; methods: string[] }>

/**
 * Classifier key → its member keys in document order. Compared by position, not by name or signature: renaming a
 * class retypes members of other classes (a parameter of type `Book`), which is an update of the same member.
 */
const memberKeys = (snapshot: DiagramSnapshot): MemberKeys =>
  new Map(
    snapshot.nodes.flatMap((node) =>
      node.nodeType === 'classifier'
        ? [
            [
              node.key,
              {
                attributes: node.attributes.map((member) => member.key),
                methods: node.methods.map((member) => member.key),
              },
            ] as const,
          ]
        : [],
    ),
  )

/** The checks shared by both diagram kinds. */
function expectStableMerge(
  doc: Y.Doc,
  diagramId: string,
  original: { ir: UseCaseDiagram | ClassDiagram; idToKey: IdToKey },
  edited: Edited<UseCaseDiagram | ClassDiagram>,
  expected: { nodeIds: string[]; edgeIds: string[]; constraintIds: string[] },
) {
  arrange(doc, diagramId)
  const before = readDiagramSnapshot(doc, diagramId)
  const { result, touched } = writtenKeys(doc, diagramId, () =>
    applyIr(doc, diagramId, edited.ir, { mode: 'merge', idToKey: original.idToKey }),
  )
  const after = readDiagramSnapshot(doc, diagramId)
  const keyOf = (id: string) => result.idToKey[id] as string
  const deletedKeys = edited.deletedIds.map((id) => original.idToKey[id] as string)

  // Every element the edit kept has the key it had.
  for (const [id, key] of Object.entries(original.idToKey)) {
    if (!edited.deletedIds.includes(id)) expect(result.idToKey[id]).toBe(key)
  }
  expect(sorted(result.deletedKeys)).toEqual(sorted(deletedKeys))

  // What is highlighted is exactly what the edit added or changed — nothing it left alone.
  expect(sorted(result.highlight.nodeKeys)).toEqual(sorted(expected.nodeIds.map(keyOf)))
  expect(sorted(result.highlight.edgeKeys)).toEqual(sorted(expected.edgeIds.map(keyOf)))
  expect(sorted(result.highlight.constraintKeys)).toEqual(sorted(expected.constraintIds.map(keyOf)))
  const highlighted = [...result.highlight.nodeKeys, ...result.highlight.edgeKeys, ...result.highlight.constraintKeys]
  expect(sorted([...result.createdKeys, ...result.updatedKeys])).toEqual(sorted(highlighted))
  expect(highlighted.some((key) => deletedKeys.includes(key))).toBe(false)

  // ...and that is all that was written: untouched elements did not receive a single Yjs update.
  const deleted = new Set(deletedKeys)
  expect(sorted(touched.nodes)).toEqual(sorted(result.highlight.nodeKeys))
  expect(sorted([...touched.edges].filter((key) => !deleted.has(key)))).toEqual(sorted(result.highlight.edgeKeys))
  expect(sorted([...touched.constraints].filter((key) => !deleted.has(key)))).toEqual(
    sorted(result.highlight.constraintKeys),
  )
  expect(touched.layout.size).toBe(0)

  // Layout of every node that is still there is the one the person made; new nodes have none yet.
  for (const node of before.nodes) expect(after.layout[node.key]).toEqual(before.layout[node.key])
  for (const key of result.createdKeys) expect(after.layout[key]).toBeUndefined()

  // Member keys survive in order; the attribute the edit appended is the only new member.
  const membersBefore = memberKeys(before)
  const membersAfter = memberKeys(after)
  expect(sorted(membersAfter.keys())).toEqual(sorted(membersBefore.keys()))
  let added = 0
  for (const [classKey, members] of membersAfter) {
    const previous = membersBefore.get(classKey)!
    expect(members.methods).toEqual(previous.methods)
    expect(members.attributes.slice(0, previous.attributes.length)).toEqual(previous.attributes)
    const appended = members.attributes.slice(previous.attributes.length)
    for (const key of appended) expect(previous.attributes.includes(key)).toBe(false)
    added += appended.length
  }
  expect(added).toBe(before.type === 'class' ? 1 : 0)
  return { result, after }
}

describe('applyIr merge on an edited copy of every sample', () => {
  for (const sample of samples) {
    it(`${sample.file} class: rename a class, add an attribute, delete a relation`, () => {
      const { doc, classId } = docFromSample(sample)
      const original = exportDiagram(doc, classId) as { ir: ClassDiagram; idToKey: IdToKey }
      const edited = editClass(original.ir)
      const classes = changedIds(original.ir.classes, edited.ir.classes)
      const relations = changedIds(original.ir.relations, edited.ir.relations)
      const constraints = changedIds(original.ir.constraints, edited.ir.constraints)
      expect(classes.added).toEqual([])
      expect(classes.updated).toContain(original.ir.classes[0]!.id)

      expectStableMerge(doc, classId, original, edited, {
        nodeIds: classes.updated,
        edgeIds: [...relations.added, ...relations.updated],
        constraintIds: [...constraints.added, ...constraints.updated],
      })
      const exported = exportDiagram(doc, classId).ir as ClassDiagram
      expect(JSON.stringify(exported.classes)).toBe(JSON.stringify(edited.ir.classes))
    })

    it(`${sample.file} use case: rename a use case, add one, delete a relation`, () => {
      const { doc, usecaseId } = docFromSample(sample)
      const original = exportDiagram(doc, usecaseId) as { ir: UseCaseDiagram; idToKey: IdToKey }
      const edited = editUseCase(original.ir)
      const nodes = changedIds(
        [...original.ir.actors, ...original.ir.useCases],
        [...edited.ir.actors, ...edited.ir.useCases],
      )
      const relations = changedIds(original.ir.relations, edited.ir.relations)
      expect(nodes).toEqual({ added: ['uc99'], updated: [original.ir.useCases[0]!.id] })
      expect(relations).toEqual({ added: ['r99'], updated: [] })

      expectStableMerge(doc, usecaseId, original, edited, {
        nodeIds: [...nodes.added, ...nodes.updated],
        edgeIds: relations.added,
        constraintIds: [],
      })
      const exported = exportDiagram(doc, usecaseId).ir as UseCaseDiagram
      expect(exported.useCases.map((useCase) => useCase.name)).toEqual(
        edited.ir.useCases.map((useCase) => useCase.name),
      )
      expect(exported.relations).toHaveLength(edited.ir.relations.length)
    })
  }

  it('re-applying an unchanged export writes nothing and highlights nothing', () => {
    for (const sample of samples) {
      const { doc, classId, usecaseId } = docFromSample(sample)
      for (const diagramId of [classId, usecaseId]) {
        const { ir, idToKey } = exportDiagram(doc, diagramId)
        const { result, touched } = writtenKeys(doc, diagramId, () =>
          applyIr(doc, diagramId, ir, { mode: 'merge', idToKey }),
        )
        expect(result.highlight).toEqual({ nodeKeys: [], edgeKeys: [], constraintKeys: [] })
        expect(result.deletedKeys).toEqual([])
        expect(Object.values(touched).every((keys) => keys.size === 0)).toBe(true)
      }
    }
  })
})

describe('applyIr merge deletes with cascade', () => {
  const sample = samples.find((s) => s.file === 'sample_007.json')!

  it('a class the edit dropped goes with its relations, constraints, layout and what others attached to it', () => {
    const { doc, classId } = docFromSample(sample)
    const original = exportDiagram(doc, classId) as { ir: ClassDiagram; idToKey: IdToKey }
    arrange(doc, classId)

    // Someone else, after the export the model worked from: a new class tied to the doomed one, a constraint on that
    // tie, and an unrelated class.
    const victim = original.ir.classes.find((item) => item.kind === 'class')!
    const victimKey = original.idToKey[victim.id]!
    const stranger = addClassifier(doc, classId, { name: 'Stranger' })
    const bystander = addClassifier(doc, classId, { name: 'Bystander' })
    const tie = connect(doc, classId, stranger, victimKey, {
      type: 'association',
      fromMultiplicity: '1',
      toMultiplicity: '0..*',
      label: 'watches',
    })
    const note = addConstraint(doc, classId, { target: tie, category: 'invariant', text: 'Watched at most once.' })
    const strangerTie = connect(doc, classId, stranger, bystander, {
      type: 'association',
      fromMultiplicity: '1',
      toMultiplicity: '1',
      label: 'knows',
    })

    // The edit, as the AI service's own cascade hands it over: the class and whatever pointed at it are gone.
    const edited = structuredClone(original.ir)
    edited.classes = edited.classes.filter((item) => item.id !== victim.id)
    const goneRelations = edited.relations.filter((r) => r.from === victim.id || r.to === victim.id).map((r) => r.id)
    edited.relations = edited.relations.filter((r) => !goneRelations.includes(r.id))
    const goneConstraints = edited.constraints
      .filter((k) => k.target === victim.id || goneRelations.includes(k.target))
      .map((k) => k.id)
    edited.constraints = edited.constraints.filter((k) => !goneConstraints.includes(k.id))
    for (const classifier of edited.classes) {
      classifier.attributes = classifier.attributes.filter((a) => !referencesType(a.type, victim.name))
    }

    const before = readDiagramSnapshot(doc, classId)
    const result = applyIr(doc, classId, edited, { mode: 'merge', idToKey: original.idToKey })
    const after = readDiagramSnapshot(doc, classId)

    const expectedGone = [
      victimKey,
      ...[...goneRelations, ...goneConstraints].map((id) => original.idToKey[id]!),
      tie,
      note,
    ]
    expect(sorted(result.deletedKeys)).toEqual(sorted(expectedGone))
    const remaining = new Set([...after.nodes, ...after.edges, ...after.constraints].map((item) => item.key))
    for (const key of expectedGone) {
      expect(remaining.has(key)).toBe(false)
      expect(after.layout[key]).toBeUndefined()
    }
    // What others added and the edit never knew about stays, and nothing points at a deleted element.
    expect(remaining.has(stranger) && remaining.has(bystander) && remaining.has(strangerTie)).toBe(true)
    const nodeKeys = new Set(after.nodes.map((node) => node.key))
    for (const edge of after.edges) expect(nodeKeys.has(edge.from) && nodeKeys.has(edge.to)).toBe(true)
    for (const constraint of after.constraints) {
      expect(nodeKeys.has(constraint.target) || after.edges.some((edge) => edge.key === constraint.target)).toBe(true)
    }
    for (const node of before.nodes)
      if (remaining.has(node.key)) expect(after.layout[node.key]).toEqual(before.layout[node.key])
  })

  it('an actor the edit dropped takes the associations others drew from it', () => {
    const { doc, usecaseId } = docFromSample(sample)
    const original = exportDiagram(doc, usecaseId) as { ir: UseCaseDiagram; idToKey: IdToKey }
    const actor = original.ir.actors.at(-1)!
    const actorKey = original.idToKey[actor.id]!
    const fresh = addUseCase(doc, usecaseId, { name: 'Rate the service' })
    const drawn = connect(doc, usecaseId, actorKey, fresh)

    const edited = structuredClone(original.ir)
    edited.actors = edited.actors.filter((item) => item.id !== actor.id)
    const goneRelations = edited.relations.filter((r) => r.from === actor.id || r.to === actor.id).map((r) => r.id)
    edited.relations = edited.relations.filter((r) => !goneRelations.includes(r.id))
    const goneConstraints = edited.constraints
      .filter((k) => k.target === actor.id || goneRelations.includes(k.target))
      .map((k) => k.id)
    edited.constraints = edited.constraints.filter((k) => !goneConstraints.includes(k.id))

    const result = applyIr(doc, usecaseId, edited, { mode: 'merge', idToKey: original.idToKey })
    expect(sorted(result.deletedKeys)).toEqual(
      sorted([actorKey, ...[...goneRelations, ...goneConstraints].map((id) => original.idToKey[id]!), drawn]),
    )
    const after = readDiagramSnapshot(doc, usecaseId)
    expect(after.nodes.some((node) => node.key === fresh)).toBe(true)
    expect(after.nodes.filter((node) => node.nodeType === 'system')).toHaveLength(1)
    expect(result.highlight).toEqual({ nodeKeys: [], edgeKeys: [], constraintKeys: [] })
  })

  it('without idToKey nothing is deleted: the IR only adds', () => {
    const { doc, usecaseId } = docFromSample(sample)
    const before = readDiagramSnapshot(doc, usecaseId)
    const result = applyIr(
      doc,
      usecaseId,
      {
        schemaVersion: '1.2',
        system: { name: before.nodes.find((node) => node.nodeType === 'system')!.name },
        actors: [{ id: 'a1', name: 'Auditor', kind: 'secondary' }],
        useCases: [],
        relations: [],
        constraints: [],
      },
      { mode: 'merge' },
    )
    expect(result.deletedKeys).toEqual([])
    expect(result.createdKeys).toHaveLength(1)
    expect(result.highlight.nodeKeys).toEqual(result.createdKeys)
    expect(readDiagramSnapshot(doc, usecaseId).nodes).toHaveLength(before.nodes.length + 1)
  })

  it('replace mode still deletes what others added, since the IR is the whole diagram', () => {
    const { doc, classId } = docFromSample(sample)
    const { ir, idToKey } = exportDiagram(doc, classId)
    const stranger = addClassifier(doc, classId, { name: 'Stranger' })
    const result = applyIr(doc, classId, ir, { mode: 'replace', idToKey })
    expect(result.deletedKeys).toEqual([stranger])
    expect(result.highlight).toEqual({ nodeKeys: [], edgeKeys: [], constraintKeys: [] })
  })
})

describe('members edited in place', () => {
  const sample = samples.find((s) => s.file === 'sample_007.json')!

  it('a renamed attribute and a method with new parameter types keep their member keys', () => {
    const { doc, classId } = docFromSample(sample)
    const { ir, idToKey } = exportDiagram(doc, classId) as { ir: ClassDiagram; idToKey: IdToKey }
    const index = ir.classes.findIndex(
      (item) => item.attributes.length > 1 && item.methods.some((m) => m.params.length > 0),
    )
    expect(index).toBeGreaterThanOrEqual(0)
    const target = ir.classes[index]!
    const before = readDiagramSnapshot(doc, classId).nodes.find((node) => node.key === idToKey[target.id])!
    if (before.nodeType !== 'classifier') throw new Error('expected a classifier')

    const edited = structuredClone(ir)
    const classifier = edited.classes[index]!
    classifier.attributes[1]!.name = `${classifier.attributes[1]!.name}Renamed`
    const methodIndex = classifier.methods.findIndex((m) => m.params.length > 0)
    classifier.methods[methodIndex]!.params[0]!.type = 'long'

    const result = applyIr(doc, classId, edited, { mode: 'merge', idToKey })
    expect(result.highlight.nodeKeys).toEqual([idToKey[target.id]])
    const after = readDiagramSnapshot(doc, classId).nodes.find((node) => node.key === idToKey[target.id])!
    if (after.nodeType !== 'classifier') throw new Error('expected a classifier')
    expect(after.attributes.map((member) => member.key)).toEqual(before.attributes.map((member) => member.key))
    expect(after.methods.map((member) => member.key)).toEqual(before.methods.map((member) => member.key))
    expect(after.attributes[1]!.name).toBe(classifier.attributes[1]!.name)
    expect(after.methods[methodIndex]!.params[0]!.type).toBe('long')
  })

  it('a member added in front does not take the key of the one that was there', () => {
    const { doc, classId } = docFromSample(sample)
    const { ir, idToKey } = exportDiagram(doc, classId) as { ir: ClassDiagram; idToKey: IdToKey }
    const index = ir.classes.findIndex((item) => item.kind === 'class' && item.attributes.length > 0)
    const target = ir.classes[index]!
    const before = readDiagramSnapshot(doc, classId).nodes.find((node) => node.key === idToKey[target.id])!
    if (before.nodeType !== 'classifier') throw new Error('expected a classifier')

    const edited = structuredClone(ir)
    edited.classes[index]!.attributes.unshift({ name: 'auditNote', type: 'String', visibility: 'private' })
    applyIr(doc, classId, edited, { mode: 'merge', idToKey })
    const after = readDiagramSnapshot(doc, classId).nodes.find((node) => node.key === idToKey[target.id])!
    if (after.nodeType !== 'classifier') throw new Error('expected a classifier')
    expect(after.attributes.slice(1).map((member) => member.key)).toEqual(before.attributes.map((member) => member.key))
    expect(before.attributes.some((member) => member.key === after.attributes[0]!.key)).toBe(false)
  })
})

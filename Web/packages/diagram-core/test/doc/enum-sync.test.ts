import { describe, expect, it } from 'vitest'
import {
  addAttribute,
  addClassifier,
  changeRelationType,
  connect,
  deleteElements,
  deleteMember,
  dependencyKey,
  renameNode,
  reverseEdge,
  updateAttribute,
  updateClassifier,
} from '../../src'
import { classifier, codesOf, edgesOf, emptyDoc, errorCode } from '../helpers/docs'
import { docFromSample, loadSamples } from '../helpers/samples'

const dependencies = (doc: Parameters<typeof edgesOf>[0], id: string) =>
  edgesOf(doc, id)
    .filter((edge) => edge.type === 'dependency')
    .map(({ key, from, to }) => ({ key, from, to }))

function bookWithStatus() {
  const { doc, id } = emptyDoc('class')
  const book = addClassifier(doc, id, { name: 'Book' })
  const status = addClassifier(doc, id, { kind: 'enum', name: 'Status' })
  return { doc, id, book, status }
}

describe('enum attribute ⇄ dependency edge', () => {
  it('adds the dependency when an attribute gets the enum type and removes it with the last such attribute', () => {
    const { doc, id, book, status } = bookWithStatus()
    const attribute = addAttribute(doc, id, book, { name: 'status' })
    expect(dependencies(doc, id)).toEqual([])
    updateAttribute(doc, id, book, attribute, { type: 'Status' })
    expect(dependencies(doc, id)).toEqual([{ key: dependencyKey(book, status), from: book, to: status }])
    const second = addAttribute(doc, id, book, { name: 'previousStatus', type: 'Status' })
    expect(dependencies(doc, id)).toHaveLength(1)
    expect(codesOf(doc, id)).toEqual([])

    updateAttribute(doc, id, book, attribute, { type: 'String' })
    expect(dependencies(doc, id)).toHaveLength(1)
    deleteMember(doc, id, book, 'attributes', second)
    expect(dependencies(doc, id)).toEqual([])
    expect(codesOf(doc, id)).toEqual([])
  })

  it('connecting a dependency towards an enum adds the backing attribute and never duplicates the edge', () => {
    const { doc, id, book, status } = bookWithStatus()
    const key = connect(doc, id, book, status)
    expect(key).toBe(dependencyKey(book, status))
    expect(classifier(doc, id, book).attributes).toMatchObject([
      { name: 'status', type: 'Status', visibility: 'private' },
    ])
    expect(connect(doc, id, book, status, { type: 'dependency' })).toBe(key)
    expect(dependencies(doc, id)).toHaveLength(1)
    expect(codesOf(doc, id)).toEqual([])
    // Derived edge: it comes back while an attribute still uses the enum.
    deleteElements(doc, id, [key])
    expect(dependencies(doc, id)).toHaveLength(1)
    expect(errorCode(() => reverseEdge(doc, id, key))).toBe('relation-not-allowed')
  })

  it('follows enum renames, kind changes and deletions', () => {
    const { doc, id, book, status } = bookWithStatus()
    addAttribute(doc, id, book, { name: 'status', type: 'Status' })
    renameNode(doc, id, status, 'CopyStatus')
    expect(classifier(doc, id, book).attributes[0]?.type).toBe('CopyStatus')
    expect(dependencies(doc, id)).toHaveLength(1)
    expect(codesOf(doc, id)).toEqual([])

    updateClassifier(doc, id, status, { kind: 'class' })
    expect(dependencies(doc, id)).toEqual([])
    updateClassifier(doc, id, status, { kind: 'enum' })
    expect(dependencies(doc, id)).toHaveLength(1)

    deleteElements(doc, id, [status])
    expect(dependencies(doc, id)).toEqual([])
    expect(codesOf(doc, id)).toEqual(['unknown-type'])
  })

  it('changing an edge into an existing enum dependency merges them', () => {
    const { doc, id, book, status } = bookWithStatus()
    const edgeKey = connect(doc, id, book, status)
    const other = addClassifier(doc, id, { name: 'Shelf' })
    const association = connect(doc, id, book, other)
    expect(errorCode(() => changeRelationType(doc, id, association, 'realization'))).toBe('relation-not-allowed')
    const dependency = connect(doc, id, other, book, { type: 'dependency' })
    expect(dependencies(doc, id).map((d) => d.key)).toEqual([edgeKey, dependency])
    expect(codesOf(doc, id)).toEqual([])
  })

  it('leaves consistent sample data untouched', () => {
    const sample = loadSamples().find((s) => s.file === 'sample_007.json')!
    const { doc, classId } = docFromSample(sample)
    const before = dependencies(doc, classId)
    const user = before[0]!.from
    const extra = addAttribute(doc, classId, user, { name: 'nickname' })
    expect(dependencies(doc, classId)).toEqual(before)
    deleteMember(doc, classId, user, 'attributes', extra)
    expect(codesOf(doc, classId)).toEqual([])
  })
})

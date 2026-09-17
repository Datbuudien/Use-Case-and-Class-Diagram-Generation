import { describe, expect, it } from 'vitest'
import {
  addAttribute,
  addClassifier,
  addConstraint,
  addLiteral,
  addMethod,
  changeRelationType,
  connect,
  deleteLiteral,
  deleteMember,
  exportDiagram,
  moveLiteral,
  moveMember,
  readDiagramSnapshot,
  renameLiteral,
  renameNode,
  reverseEdge,
  updateAttribute,
  updateClassifier,
  updateEdge,
  updateMethod,
  type ClassDiagram,
} from '../../src'
import { classifier, codesOf, edge, emptyDoc, errorCode } from '../helpers/docs'

describe('classifier commands', () => {
  it('creates lint-valid classes, interfaces and enums with unique names', () => {
    const { doc, id } = emptyDoc('class')
    addClassifier(doc, id)
    addClassifier(doc, id)
    addClassifier(doc, id, { kind: 'interface' })
    addClassifier(doc, id, { kind: 'enum', name: 'Status' })
    const ir = exportDiagram(doc, id).ir as ClassDiagram
    expect(ir.classes).toEqual([
      { id: 'c1', name: 'Class1', kind: 'class', isAbstract: false, attributes: [], methods: [] },
      { id: 'c2', name: 'Class2', kind: 'class', isAbstract: false, attributes: [], methods: [] },
      { id: 'c3', name: 'Interface1', kind: 'interface', isAbstract: true, attributes: [], methods: [] },
      { id: 'c4', name: 'Status', kind: 'enum', isAbstract: false, attributes: [], methods: [], literals: ['VALUE'] },
    ])
    expect(codesOf(doc, id)).toEqual([])
    expect(errorCode(() => addClassifier(doc, id, { name: '' }))).toBe('name-required')
  })

  it('keeps the lint shape on kind changes without dropping members', () => {
    const { doc, id } = emptyDoc('class')
    const key = addClassifier(doc, id)
    addMethod(doc, id, key, { name: 'describe', returnType: 'String' })
    updateClassifier(doc, id, key, { kind: 'interface' })
    expect(classifier(doc, id, key)).toMatchObject({ kind: 'interface', isAbstract: true })
    updateClassifier(doc, id, key, { kind: 'enum' })
    expect(classifier(doc, id, key)).toMatchObject({ kind: 'enum', isAbstract: false, literals: ['VALUE'] })
    expect(classifier(doc, id, key).methods).toHaveLength(1)
    updateClassifier(doc, id, key, { kind: 'class', isAbstract: true })
    expect(classifier(doc, id, key)).toMatchObject({ kind: 'class', isAbstract: true, literals: [] })
    updateClassifier(doc, id, key, { kind: 'class' })
    expect(errorCode(() => updateClassifier(doc, id, 'ghost', { isAbstract: true }))).toBe('element-not-found')
  })

  it('renaming a classifier rewrites every type reference', () => {
    const { doc, id } = emptyDoc('class')
    const book = addClassifier(doc, id, { name: 'Book' })
    const shelf = addClassifier(doc, id, { name: 'Shelf' })
    addAttribute(doc, id, shelf, { name: 'books', type: 'List<Book>' })
    addAttribute(doc, id, shelf, { name: 'featured', type: 'Book' })
    addAttribute(doc, id, shelf, { name: 'label', type: 'String' })
    addMethod(doc, id, shelf, {
      name: 'find',
      returnType: 'Book',
      params: [
        { name: 'title', type: 'String' },
        { name: 'like', type: 'Book', isNullable: true },
      ],
    })
    addMethod(doc, id, shelf, { name: 'count', returnType: 'int' })
    renameNode(doc, id, book, 'Title')
    const node = classifier(doc, id, shelf)
    expect(node.attributes.map((a) => a.type)).toEqual(['List<Title>', 'Title', 'String'])
    expect(node.methods[0]).toMatchObject({
      returnType: 'Title',
      params: [
        { name: 'title', type: 'String', isNullable: false },
        { name: 'like', type: 'Title', isNullable: true },
      ],
    })
    expect(codesOf(doc, id)).toEqual([])
  })
})

describe('member commands', () => {
  it('adds, updates, moves and deletes attributes in canonical form', () => {
    const { doc, id } = emptyDoc('class')
    const key = addClassifier(doc, id, { name: 'Book' })
    const first = addAttribute(doc, id, key)
    const second = addAttribute(doc, id, key, { name: 'MAX_COPIES', type: 'int', isStatic: true, defaultValue: '5' })
    expect(codesOf(doc, id)).toEqual([])

    updateAttribute(doc, id, key, first, { name: 'title', isNullable: true, isDerived: false, visibility: 'public' })
    expect((exportDiagram(doc, id).ir as ClassDiagram).classes[0]!.attributes).toEqual([
      { name: 'title', type: 'String', visibility: 'public', isNullable: true },
      { name: 'MAX_COPIES', type: 'int', visibility: 'private', isStatic: true, defaultValue: '5' },
    ])
    updateAttribute(doc, id, key, second, { isStatic: false, defaultValue: null, name: 'maxCopies' })
    updateAttribute(doc, id, key, first, { isNullable: false })
    moveMember(doc, id, key, 'attributes', second, -1)
    moveMember(doc, id, key, 'attributes', second, -1)
    expect(classifier(doc, id, key).attributes.map((a) => [a.name, a.isNullable, a.defaultValue])).toEqual([
      ['maxCopies', false, undefined],
      ['title', false, undefined],
    ])
    deleteMember(doc, id, key, 'attributes', first)
    expect(classifier(doc, id, key).attributes.map((a) => a.key)).toEqual([second])

    expect(errorCode(() => addAttribute(doc, id, key, { type: ' ' }))).toBe('type-required')
    expect(errorCode(() => updateAttribute(doc, id, key, second, { name: '' }))).toBe('name-required')
    expect(errorCode(() => updateAttribute(doc, id, key, 'ghost', { name: 'x' }))).toBe('member-not-found')
    expect(errorCode(() => deleteMember(doc, id, key, 'methods', second))).toBe('member-not-found')
  })

  it('adds, updates, moves and deletes methods', () => {
    const { doc, id } = emptyDoc('class')
    const key = addClassifier(doc, id, { name: 'Loan' })
    const renew = addMethod(doc, id, key)
    const close = addMethod(doc, id, key, { name: 'close', isStatic: true })
    updateMethod(doc, id, key, renew, {
      name: 'renew',
      returnType: 'boolean',
      visibility: 'protected',
      params: [{ name: ' days ', type: 'int' }],
    })
    updateMethod(doc, id, key, renew, { params: [{ name: 'days', type: 'int' }] })
    moveMember(doc, id, key, 'methods', renew, 1)
    expect((exportDiagram(doc, id).ir as ClassDiagram).classes[0]!.methods).toEqual([
      { name: 'close', returnType: 'void', visibility: 'public', isStatic: true, params: [] },
      { name: 'renew', returnType: 'boolean', visibility: 'protected', params: [{ name: 'days', type: 'int' }] },
    ])
    expect(errorCode(() => updateMethod(doc, id, key, renew, { params: [{ name: '', type: 'int' }] }))).toBe(
      'name-required',
    )
    expect(errorCode(() => addMethod(doc, id, key, { returnType: '' }))).toBe('type-required')
    deleteMember(doc, id, key, 'methods', close)
    expect(classifier(doc, id, key).methods.map((m) => m.name)).toEqual(['renew'])
    expect(codesOf(doc, id)).toEqual([])
  })

  it('manages enum literals by value', () => {
    const { doc, id } = emptyDoc('class')
    const key = addClassifier(doc, id, { kind: 'enum', name: 'Status' })
    expect(addLiteral(doc, id, key)).toBe('VALUE2')
    addLiteral(doc, id, key, ' LOST ')
    renameLiteral(doc, id, key, 'VALUE', 'AVAILABLE')
    renameLiteral(doc, id, key, 'VALUE2', 'VALUE2')
    moveLiteral(doc, id, key, 'LOST', -1)
    moveLiteral(doc, id, key, 'AVAILABLE', -1)
    expect(classifier(doc, id, key).literals).toEqual(['AVAILABLE', 'LOST', 'VALUE2'])
    deleteLiteral(doc, id, key, 'VALUE2')
    expect(classifier(doc, id, key).literals).toEqual(['AVAILABLE', 'LOST'])
    expect(errorCode(() => renameLiteral(doc, id, key, 'GONE', 'X'))).toBe('member-not-found')
    expect(errorCode(() => addLiteral(doc, id, key, ''))).toBe('name-required')
    expect(codesOf(doc, id)).toEqual([])
  })
})

describe('class relation commands', () => {
  it('fills multiplicities and a camelCase role label, distinct for parallel edges', () => {
    const { doc, id } = emptyDoc('class')
    const member = addClassifier(doc, id, { name: 'Member' })
    const loan = addClassifier(doc, id, { name: 'BookLoan' })
    const first = connect(doc, id, member, loan)
    const second = connect(doc, id, member, loan, { type: 'association' })
    expect(edge(doc, id, first)).toMatchObject({
      type: 'association',
      fromMultiplicity: '1',
      toMultiplicity: '0..*',
      label: 'bookLoan',
    })
    expect(edge(doc, id, second).label).toBe('bookLoan2')
    const custom = connect(doc, id, loan, member, {
      type: 'aggregation',
      label: ' borrower ',
      fromMultiplicity: '0..*',
      toMultiplicity: '1',
    })
    expect(edge(doc, id, custom)).toMatchObject({ fromMultiplicity: '0..*', toMultiplicity: '1', label: 'borrower' })
    expect(codesOf(doc, id)).toEqual([])
  })

  it('keeps composition whole side at 1 or 0..1 and follows legal directions', () => {
    const { doc, id } = emptyDoc('class')
    const order = addClassifier(doc, id, { name: 'Order' })
    const line = addClassifier(doc, id, { name: 'OrderLine' })
    const payable = addClassifier(doc, id, { kind: 'interface', name: 'Payable' })
    const composition = connect(doc, id, order, line, { type: 'composition', fromMultiplicity: '0..*' })
    expect(edge(doc, id, composition).fromMultiplicity).toBe('1')
    const realization = connect(doc, id, payable, order, { type: 'realization' })
    expect(edge(doc, id, realization)).toMatchObject({ from: order, to: payable })
    expect(edge(doc, id, realization).fromMultiplicity).toBeUndefined()
    expect(errorCode(() => connect(doc, id, order, payable, { type: 'inheritance' }))).toBe('relation-not-allowed')
    expect(codesOf(doc, id)).toEqual([])
  })

  it('reshapes an edge when its type changes', () => {
    const { doc, id } = emptyDoc('class')
    const vehicle = addClassifier(doc, id, { name: 'Vehicle' })
    const car = addClassifier(doc, id, { name: 'Car' })
    const service = addClassifier(doc, id, { kind: 'interface', name: 'Service' })
    const key = connect(doc, id, car, vehicle)
    changeRelationType(doc, id, key, 'inheritance')
    expect(edge(doc, id, key)).toEqual(expect.objectContaining({ type: 'inheritance' }))
    expect(edge(doc, id, key)).not.toHaveProperty('label')
    expect(edge(doc, id, key)).not.toHaveProperty('fromMultiplicity')
    changeRelationType(doc, id, key, 'composition')
    expect(edge(doc, id, key)).toMatchObject({ fromMultiplicity: '1', toMultiplicity: '0..*', label: 'vehicle' })

    const towards = connect(doc, id, service, car, { type: 'dependency' })
    changeRelationType(doc, id, towards, 'realization')
    expect(edge(doc, id, towards)).toMatchObject({ type: 'realization', from: car, to: service })
    expect(errorCode(() => changeRelationType(doc, id, towards, 'include'))).toBe('relation-not-allowed')
    expect(codesOf(doc, id)).toEqual([])
  })

  it('reverses edges with their multiplicities', () => {
    const { doc, id } = emptyDoc('class')
    const order = addClassifier(doc, id, { name: 'Order' })
    const line = addClassifier(doc, id, { name: 'OrderLine' })
    const key = connect(doc, id, order, line, { type: 'aggregation', fromMultiplicity: '0..1', toMultiplicity: '1..*' })
    reverseEdge(doc, id, key)
    expect(edge(doc, id, key)).toMatchObject({
      from: line,
      to: order,
      fromMultiplicity: '1..*',
      toMultiplicity: '0..1',
    })
    changeRelationType(doc, id, key, 'composition')
    expect(edge(doc, id, key).fromMultiplicity).toBe('1')
  })

  it('updates labels and multiplicities, removing blank values', () => {
    const { doc, id } = emptyDoc('class')
    const a = addClassifier(doc, id)
    const b = addClassifier(doc, id)
    const key = connect(doc, id, a, b)
    updateEdge(doc, id, key, { label: ' holds ', fromMultiplicity: '0..1', toMultiplicity: ' ' })
    expect(edge(doc, id, key)).toMatchObject({ label: 'holds', fromMultiplicity: '0..1' })
    expect(edge(doc, id, key).toMultiplicity).toBeUndefined()
    updateEdge(doc, id, key, { label: null, fromMultiplicity: null })
    expect(edge(doc, id, key)).not.toHaveProperty('label')
    expect(codesOf(doc, id)).toEqual(['multiplicity-required'])
  })

  it('targets constraints at classifiers and relations', () => {
    const { doc, id } = emptyDoc('class')
    const a = addClassifier(doc, id)
    const b = addClassifier(doc, id)
    const key = connect(doc, id, a, b)
    addConstraint(doc, id, { target: key, category: 'invariant', text: 'At most one active link.' })
    addConstraint(doc, id, { target: a, category: 'uniqueness', text: 'Unique name.' })
    expect(readDiagramSnapshot(doc, id).constraints.map((k) => k.target)).toEqual([key, a])
    expect(codesOf(doc, id)).toEqual([])
  })
})

describe('classifier placement', () => {
  it('places a new classifier where it was dropped', () => {
    const { doc, id } = emptyDoc('class')
    const key = addClassifier(doc, id, { kind: 'enum', at: { x: 120, y: 80 } })
    expect(readDiagramSnapshot(doc, id).layout[key]).toEqual({ x: 120, y: 80 })
    expect(codesOf(doc, id)).toEqual([])
  })
})

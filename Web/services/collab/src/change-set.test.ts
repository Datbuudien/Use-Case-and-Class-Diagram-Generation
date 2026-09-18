import { applyIr, createDiagram, exportDiagram, type ExportedDiagram } from '@uml/diagram-core'
import { describe, expect, it } from 'vitest'
import * as Y from 'yjs'
import { batchKeys, diffDiagram, type Change } from './change-set'

const DIAGRAM = 'd1'

const usecase = (parts: Partial<Record<string, unknown>> = {}) => ({
  schemaVersion: '1.2',
  system: { name: 'Library' },
  actors: [{ id: 'a1', name: 'Member', kind: 'primary' }],
  useCases: [{ id: 'uc1', name: 'Borrow Book', description: 'A member borrows a book.' }],
  relations: [{ id: 'r1', type: 'association', from: 'a1', to: 'uc1' }],
  constraints: [],
  ...parts,
})

const classes = (parts: Partial<Record<string, unknown>> = {}) => ({
  schemaVersion: '1.2',
  classes: [
    {
      id: 'c1',
      name: 'Book',
      kind: 'class',
      isAbstract: false,
      attributes: [{ name: 'title', type: 'String', visibility: 'private' }],
      methods: [{ name: 'borrow', returnType: 'void', visibility: 'public', params: [] }],
    },
  ],
  relations: [],
  constraints: [],
  ...parts,
})

/**
 * Puts an IR into a document and takes it back out, which is what an apply does: ids are handed out again on the way
 * out, so the exports being compared are exactly the ones the service compares.
 */
function roundTrip(type: 'usecase' | 'class', irs: readonly unknown[]): ExportedDiagram[] {
  const doc = new Y.Doc()
  const diagramId = createDiagram(doc, { type, name: 'Test', systemName: 'Library' })
  return irs.map((ir) => {
    applyIr(doc, diagramId, ir, { mode: 'replace', idToKey: exportDiagram(doc, diagramId).idToKey })
    return exportDiagram(doc, diagramId)
  })
}

const diff = (type: 'usecase' | 'class', before: unknown, after: unknown): Change[] => {
  const [first, second] = roundTrip(type, [before, after])
  return diffDiagram(first!, second!, DIAGRAM)
}

const summary = (changes: readonly Change[]) => changes.map(({ op, kind, ref, name }) => `${op} ${kind} ${ref} ${name}`)

describe('diffDiagram on a use case diagram', () => {
  it('reports nothing when the diagram is applied again unchanged', () => {
    expect(diff('usecase', usecase(), usecase())).toEqual([])
  })

  it('reports an added actor and the relation that came with it', () => {
    const after = usecase({
      actors: [
        { id: 'a1', name: 'Member', kind: 'primary' },
        { id: 'a2', name: 'Librarian', kind: 'primary' },
      ],
      relations: [
        { id: 'r1', type: 'association', from: 'a1', to: 'uc1' },
        { id: 'r2', type: 'association', from: 'a2', to: 'uc1' },
      ],
    })
    expect(summary(diff('usecase', usecase(), after))).toEqual([
      'added actor a2 Librarian',
      'added relation r2 association',
    ])
  })

  /**
   * The case an id-based diff gets wrong. The model puts its new actor first, so after the apply the document reads
   * Librarian, Member — and the exporter, which numbers in document order, calls the untouched Member `a2` where it
   * used to be `a1`. The relation that nobody touched now says `a2 → uc1`.
   */
  it('does not report elements whose ids only moved because something was inserted before them', () => {
    const after = usecase({
      actors: [
        { id: 'a2', name: 'Librarian', kind: 'primary' },
        { id: 'a1', name: 'Member', kind: 'primary' },
      ],
      relations: [{ id: 'r1', type: 'association', from: 'a1', to: 'uc1' }],
    })
    const [before, applied] = roundTrip('usecase', [usecase(), after])
    // The premise of the test: the untouched actor really did come back with a different id.
    expect(before!.idToKey.a1).toBe(applied!.idToKey.a2)

    expect(summary(diffDiagram(before!, applied!, DIAGRAM))).toEqual(['added actor a1 Librarian'])
  })

  it('reports a renamed use case and a renamed system, once each', () => {
    const after = usecase({
      system: { name: 'Library System' },
      useCases: [{ id: 'uc1', name: 'Borrow Copy', description: 'A member borrows a book.' }],
    })
    expect(summary(diff('usecase', usecase(), after))).toEqual([
      'updated system system Library System',
      'updated usecase uc1 Borrow Copy',
    ])
  })

  it('reports a deleted use case with the relation that pointed at it', () => {
    const after = usecase({ useCases: [], relations: [] })
    expect(summary(diff('usecase', usecase(), after))).toEqual([
      'deleted usecase uc1 Borrow Book',
      'deleted relation r1 association',
    ])
  })

  it('reports a relation whose type changed, not the elements it joins', () => {
    const before = usecase({
      useCases: [
        { id: 'uc1', name: 'Borrow Book', description: 'A member borrows a book.' },
        { id: 'uc2', name: 'Check Card', description: 'The card is checked.' },
      ],
      relations: [
        { id: 'r1', type: 'association', from: 'a1', to: 'uc1' },
        { id: 'r2', type: 'include', from: 'uc1', to: 'uc2' },
      ],
    })
    const after = usecase({
      useCases: (before.useCases as unknown[]).slice(),
      relations: [
        { id: 'r1', type: 'association', from: 'a1', to: 'uc1' },
        { id: 'r2', type: 'extend', from: 'uc1', to: 'uc2', condition: 'card expired' },
      ],
    })
    expect(summary(diff('usecase', before, after))).toEqual(['updated relation r2 extend'])
  })

  it('reports constraints by what they say, not by the id of their target', () => {
    const before = usecase({
      useCases: [
        { id: 'uc1', name: 'Borrow Book', description: 'A member borrows a book.' },
        { id: 'uc2', name: 'Return Book', description: 'A member returns a book.' },
      ],
      relations: [
        { id: 'r1', type: 'association', from: 'a1', to: 'uc1' },
        { id: 'r2', type: 'association', from: 'a1', to: 'uc2' },
      ],
      constraints: [{ id: 'k1', target: 'uc2', category: 'precondition', text: 'Signed in' }],
    })
    // The model returns the same diagram with the two use cases the other way round: the constraint still points at
    // "Return Book", but that use case is now `uc1` rather than `uc2`.
    const after = usecase({
      useCases: [
        { id: 'uc2', name: 'Return Book', description: 'A member returns a book.' },
        { id: 'uc1', name: 'Borrow Book', description: 'A member borrows a book.' },
      ],
      relations: [
        { id: 'r1', type: 'association', from: 'a1', to: 'uc1' },
        { id: 'r2', type: 'association', from: 'a1', to: 'uc2' },
      ],
      constraints: [{ id: 'k1', target: 'uc2', category: 'precondition', text: 'Signed in' }],
    })
    const [first, second] = roundTrip('usecase', [before, after])
    expect(first!.idToKey.uc2).toBe(second!.idToKey.uc1)

    expect(summary(diffDiagram(first!, second!, DIAGRAM))).toEqual([])
  })

  it('reports everything as added when the diagram was empty', () => {
    const empty = usecase({ actors: [], useCases: [], relations: [] })
    expect(summary(diff('usecase', empty, usecase()))).toEqual([
      'added actor a1 Member',
      'added usecase uc1 Borrow Book',
      'added relation r1 association',
    ])
  })
})

describe('diffDiagram on a class diagram', () => {
  it('reports nothing when the diagram is applied again unchanged', () => {
    expect(diff('class', classes(), classes())).toEqual([])
  })

  it('reports a member on its own, without calling the class changed', () => {
    const after = classes({
      classes: [
        {
          id: 'c1',
          name: 'Book',
          kind: 'class',
          isAbstract: false,
          attributes: [
            { name: 'title', type: 'String', visibility: 'private' },
            { name: 'isbn', type: 'String', visibility: 'private' },
          ],
          methods: [{ name: 'borrow', returnType: 'void', visibility: 'public', params: [] }],
        },
      ],
    })
    expect(summary(diff('class', classes(), after))).toEqual(['added attribute c1.attributes[isbn] isbn'])
  })

  it('reports a member whose type changed as updated, and one that went as deleted', () => {
    const after = classes({
      classes: [
        {
          id: 'c1',
          name: 'Book',
          kind: 'class',
          isAbstract: false,
          attributes: [{ name: 'title', type: 'String', visibility: 'public' }],
          methods: [],
        },
      ],
    })
    expect(summary(diff('class', classes(), after))).toEqual([
      'updated attribute c1.attributes[title] title',
      'deleted method c1.methods[borrow()] borrow',
    ])
  })

  /** Overloads are two methods, so the path carries the parameter types the lint uses to tell them apart. */
  it('tells overloads of the same name apart', () => {
    const withOverloads = classes({
      classes: [
        {
          id: 'c1',
          name: 'Book',
          kind: 'class',
          isAbstract: false,
          attributes: [{ name: 'title', type: 'String', visibility: 'private' }],
          methods: [
            { name: 'borrow', returnType: 'void', visibility: 'public', params: [] },
            {
              name: 'borrow',
              returnType: 'void',
              visibility: 'public',
              params: [{ name: 'until', type: 'Date' }],
            },
          ],
        },
      ],
    })
    expect(summary(diff('class', classes(), withOverloads))).toEqual(['added method c1.methods[borrow(Date)] borrow'])
  })

  it('reports the class itself when its own fields change', () => {
    const after = classes({
      classes: [
        {
          id: 'c1',
          name: 'Publication',
          kind: 'class',
          isAbstract: true,
          attributes: [{ name: 'title', type: 'String', visibility: 'private' }],
          methods: [{ name: 'borrow', returnType: 'void', visibility: 'public', params: [] }],
        },
      ],
    })
    expect(summary(diff('class', classes(), after))).toEqual(['updated class c1 Publication'])
  })

  it('names the kind of a classifier when it is added', () => {
    const before = classes({ classes: [], relations: [], constraints: [] })
    const enumeration = {
      id: 'c1',
      name: 'Status',
      kind: 'enum',
      isAbstract: false,
      attributes: [],
      methods: [],
      literals: ['ON_LOAN', 'AVAILABLE'],
    }

    expect(summary(diff('class', before, classes({ classes: [enumeration] })))).toEqual(['added enum c1 Status'])
  })

  it('reports a literal added to an enum that was already there', () => {
    const enumeration = {
      id: 'c1',
      name: 'Status',
      kind: 'enum',
      isAbstract: false,
      attributes: [],
      methods: [],
      literals: ['ON_LOAN'],
    }
    const before = classes({ classes: [enumeration], relations: [], constraints: [] })
    const after = classes({
      classes: [{ ...enumeration, literals: ['ON_LOAN', 'AVAILABLE'] }],
      relations: [],
      constraints: [],
    })

    expect(summary(diff('class', before, after))).toEqual(['added literal c1.literals[AVAILABLE] AVAILABLE'])
  })

  it('reports a whole class that went, without listing its members one by one', () => {
    const after = classes({ classes: [], relations: [] })
    expect(summary(diff('class', classes(), after))).toEqual(['deleted class c1 Book'])
  })

  it('reports a mixed apply once per thing that changed', () => {
    const before = classes({
      classes: [
        {
          id: 'c1',
          name: 'Book',
          kind: 'class',
          isAbstract: false,
          attributes: [{ name: 'title', type: 'String', visibility: 'private' }],
          methods: [],
        },
        { id: 'c2', name: 'Loan', kind: 'class', isAbstract: false, attributes: [], methods: [] },
      ],
      relations: [
        {
          id: 'e1',
          type: 'association',
          from: 'c1',
          to: 'c2',
          fromMultiplicity: '1',
          toMultiplicity: '0..*',
          label: 'loans',
        },
      ],
    })
    const after = classes({
      classes: [
        {
          id: 'c1',
          name: 'Book',
          kind: 'class',
          isAbstract: false,
          attributes: [
            { name: 'title', type: 'String', visibility: 'private' },
            { name: 'isbn', type: 'String', visibility: 'private' },
          ],
          methods: [],
        },
        { id: 'c2', name: 'Borrowing', kind: 'class', isAbstract: false, attributes: [], methods: [] },
        { id: 'c3', name: 'Member', kind: 'class', isAbstract: false, attributes: [], methods: [] },
      ],
      relations: [
        {
          id: 'e1',
          type: 'aggregation',
          from: 'c1',
          to: 'c2',
          fromMultiplicity: '1',
          toMultiplicity: '0..*',
          label: 'loans',
        },
      ],
    })
    expect(summary(diff('class', before, after))).toEqual([
      'updated class c2 Borrowing',
      'added class c3 Member',
      'added attribute c1.attributes[isbn] isbn',
      'updated relation e1 aggregation',
    ])
  })
})

describe('batchKeys', () => {
  it('names the nodes and edges an editor should mark, each once', () => {
    const after = classes({
      classes: [
        {
          id: 'c1',
          name: 'Book',
          kind: 'class',
          isAbstract: false,
          attributes: [
            { name: 'title', type: 'String', visibility: 'private' },
            { name: 'isbn', type: 'String', visibility: 'private' },
          ],
          methods: [],
        },
        { id: 'c2', name: 'Loan', kind: 'class', isAbstract: false, attributes: [], methods: [] },
      ],
      relations: [
        {
          id: 'e1',
          type: 'association',
          from: 'c1',
          to: 'c2',
          fromMultiplicity: '1',
          toMultiplicity: '0..*',
          label: 'loans',
        },
      ],
    })
    const changes = diff('class', classes(), after)
    const { nodeKeys, edgeKeys } = batchKeys(changes)

    // Book changed only through its members, so it is marked once, by its own key.
    expect(nodeKeys).toHaveLength(2)
    expect(edgeKeys).toHaveLength(1)
    expect(new Set(nodeKeys).size).toBe(2)
  })

  it('has nothing to mark when nothing changed', () => {
    expect(batchKeys([])).toEqual({ nodeKeys: [], edgeKeys: [] })
  })
})

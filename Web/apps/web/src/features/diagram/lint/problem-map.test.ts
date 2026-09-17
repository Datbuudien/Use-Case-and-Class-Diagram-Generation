import { readDiagramSnapshot, snapshotToIr, type LintError } from '@uml/diagram-core'
import { describe, expect, it } from 'vitest'
import { danglingEdgeDoc, docFromIr } from '@/test/diagram-fixtures'
import { lintSnapshot, mapProblems } from './problem-map'

const classifier = (id: string, name: string, extra: object = {}) => ({
  id,
  name,
  kind: 'class',
  isAbstract: false,
  attributes: [],
  methods: [],
  ...extra,
})

const classIr = (classes: object[], relations: object[] = [], constraints: object[] = []) => ({
  schemaVersion: '1.2',
  classes,
  relations,
  constraints,
})

function mapped(fixture: ReturnType<typeof docFromIr>, errors: LintError[]) {
  const snapshot = readDiagramSnapshot(fixture.doc, fixture.diagramId)
  return mapProblems(snapshot, snapshotToIr(snapshot), errors)
}

describe('lint problems mapped to document keys', () => {
  it('marks the element named by an id path', () => {
    const fixture = docFromIr('usecase', {
      schemaVersion: '1.2',
      system: { name: 'Library' },
      actors: [{ id: 'a1', name: 'Member', kind: 'primary' }],
      useCases: [{ id: 'uc1', name: 'Borrow Book', description: 'Member borrows a book.' }],
      relations: [],
      constraints: [],
    })
    const report = lintSnapshot(readDiagramSnapshot(fixture.doc, fixture.diagramId))
    const useCase = fixture.idToKey.uc1!
    expect(report.problems.map((problem) => [problem.error.code, problem.targets])).toEqual([
      ['orphan-usecase', [{ kind: 'node', key: useCase }]],
    ])
    expect(report.byKey.get(useCase)?.map((error) => error.code)).toEqual(['orphan-usecase'])
  })

  it('marks the class of a member path', () => {
    const fixture = docFromIr(
      'class',
      classIr([classifier('c1', 'Book', { attributes: [{ name: 'Title', type: 'String', visibility: 'private' }] })]),
    )
    const [problem] = lintSnapshot(readDiagramSnapshot(fixture.doc, fixture.diagramId)).problems
    expect(problem?.error).toMatchObject({ code: 'naming', path: 'class.classes[c1].attributes[Title]' })
    expect(problem?.targets).toEqual([{ kind: 'node', key: fixture.idToKey.c1 }])
  })

  it('resolves schema errors by index and the system name to the boundary', () => {
    const fixture = docFromIr('class', classIr([classifier('c1', 'Book'), classifier('c2', 'Author')]))
    const report = mapped(fixture, [{ code: 'schema', path: 'class.classes[1].name', message: 'Too small' }])
    expect(report.problems[0]?.targets).toEqual([{ kind: 'node', key: fixture.idToKey.c2 }])

    const useCases = docFromIr('usecase', {
      schemaVersion: '1.2',
      system: { name: 'Library' },
      actors: [],
      useCases: [],
      relations: [],
      constraints: [],
    })
    const system = readDiagramSnapshot(useCases.doc, useCases.diagramId).nodes[0]!
    const systemReport = mapped(useCases, [{ code: 'schema', path: 'usecase.system.name', message: 'Too small' }])
    expect(systemReport.problems[0]?.targets).toEqual([{ kind: 'node', key: system.key }])
  })

  it('reads the elements of collection-level errors from their message', () => {
    const association = { type: 'association', fromMultiplicity: '1', toMultiplicity: '0..*' }
    const fixture = docFromIr(
      'class',
      classIr(
        [classifier('c1', 'Book'), classifier('c2', 'Author'), classifier('c3', 'Shelf')],
        [
          { id: 'e1', type: 'inheritance', from: 'c1', to: 'c3' },
          { id: 'e2', type: 'inheritance', from: 'c3', to: 'c1' },
          { id: 'e3', from: 'c1', to: 'c2', ...association },
          { id: 'e4', from: 'c1', to: 'c2', ...association },
        ],
      ),
    )
    const { problems } = lintSnapshot(readDiagramSnapshot(fixture.doc, fixture.diagramId))
    const byCode = (code: string) => problems.filter((problem) => problem.error.code === code)
    expect(byCode('cycle').map((problem) => problem.targets)).toEqual([
      [{ kind: 'node', key: fixture.idToKey.c1 }],
      [{ kind: 'node', key: fixture.idToKey.c3 }],
    ])
    expect(byCode('multi-edge-label').map((problem) => problem.targets)).toEqual([
      [
        { kind: 'edge', key: fixture.idToKey.e3 },
        { kind: 'edge', key: fixture.idToKey.e4 },
      ],
    ])
  })

  it('points constraint errors at the constrained element', () => {
    const fixture = docFromIr(
      'class',
      classIr([classifier('c1', 'Book')], [], [{ id: 'k1', target: 'c1', category: 'invariant', text: 'Unique ISBN' }]),
    )
    const report = mapped(fixture, [{ code: 'dup-id', path: 'class.constraints[k1]', message: 'duplicate' }])
    expect(report.problems[0]?.targets).toEqual([{ kind: 'node', key: fixture.idToKey.c1 }])
  })

  it('keeps diagram-level errors without targets', () => {
    const fixture = docFromIr('class', classIr([classifier('c1', 'Book')]))
    const report = mapped(fixture, [{ code: 'schema', path: 'class.schemaVersion', message: 'Invalid input' }])
    expect(report.problems[0]?.targets).toEqual([])
    expect(report.byKey.size).toBe(0)
  })

  it('offers to delete a relation whose endpoint no longer exists instead of marking it', () => {
    const { doc, diagramId, edge } = danglingEdgeDoc()
    const report = lintSnapshot(readDiagramSnapshot(doc, diagramId))
    expect(report.problems).toEqual([expect.objectContaining({ targets: [], danglingEdgeKey: edge })])
    expect(report.problems[0]?.error.code).toBe('missing-endpoint')
    expect(report.byKey.has(edge)).toBe(false)
  })
})

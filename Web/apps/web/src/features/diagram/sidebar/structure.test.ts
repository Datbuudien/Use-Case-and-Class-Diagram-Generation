import {
  addActor,
  addClassifier,
  addUseCase,
  createDiagram,
  readDiagramSnapshot,
  type DiagramType,
} from '@uml/diagram-core'
import { describe, expect, it } from 'vitest'
import * as Y from 'yjs'
import { groupElements } from './structure'

function namesByKind(type: DiagramType, fill: (doc: Y.Doc, diagramId: string) => void) {
  const doc = new Y.Doc()
  const diagramId = createDiagram(doc, { type, name: 'Model' })
  fill(doc, diagramId)
  return groupElements(readDiagramSnapshot(doc, diagramId)!).map(({ kind, nodes }) => [
    kind,
    nodes.map((node) => node.name),
  ])
}

describe('the list of elements', () => {
  it('sorts classifiers by kind, then by name the way a reader counts', () => {
    const groups = namesByKind('class', (doc, id) => {
      addClassifier(doc, id, { name: 'LoanStatus', kind: 'enum' })
      addClassifier(doc, id, { name: 'Class10' })
      addClassifier(doc, id, { name: 'Payable', kind: 'interface' })
      addClassifier(doc, id, { name: 'Class2' })
    })
    expect(groups).toEqual([
      ['class', ['Class2', 'Class10']],
      ['interface', ['Payable']],
      ['enum', ['LoanStatus']],
    ])
  })

  it('leaves out the kinds a diagram does not have', () => {
    const kinds = namesByKind('usecase', (doc, id) => {
      addUseCase(doc, id, { name: 'Trả sách' })
      addUseCase(doc, id, { name: 'Đặt chỗ' })
      addActor(doc, id, { name: 'Thủ thư' })
    }).filter(([kind]) => kind !== 'system')
    expect(kinds).toEqual([
      ['actor', ['Thủ thư']],
      ['usecase', ['Đặt chỗ', 'Trả sách']],
    ])
  })
})

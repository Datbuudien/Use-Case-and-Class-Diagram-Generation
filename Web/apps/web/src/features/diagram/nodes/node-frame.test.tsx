import { createDiagram, readDiagramSnapshot, type LintError } from '@uml/diagram-core'
import { render, screen } from '@testing-library/react'
import { ReactFlow, ReactFlowProvider } from '@xyflow/react'
import { describe, expect, it } from 'vitest'
import * as Y from 'yjs'
import { TooltipProvider } from '@/shared/ui/tooltip'
import { DiagramContext } from '../canvas/diagram-context'
import type { UmlFlowNode } from '../canvas/flow-types'
import { nodeTypes } from '../canvas/registry'
import { nodeFrame } from './node-frame'

const problem: LintError = { code: 'naming', path: 'x', message: 'bad name' }

describe('nodeFrame', () => {
  it('marks a selected node with the themed selection class, not a fixed brand colour', () => {
    expect(nodeFrame(true, []).split(' ')).toEqual(['uml-frame', 'uml-selected'])
    expect(nodeFrame(true, [])).not.toMatch(/outline-brand/)
    expect(nodeFrame(false, [])).toBe('uml-frame')
  })

  it('keeps the lint ring beside the selection', () => {
    expect(nodeFrame(true, [problem]).split(' ')).toEqual(['uml-frame', 'uml-selected', 'ring-2', 'ring-destructive'])
  })
})

const NODES: UmlFlowNode[] = [
  { id: 'a', type: 'actor', position: { x: 0, y: 0 }, data: { name: 'Reader', kind: 'primary' } },
  { id: 'u', type: 'usecase', position: { x: 200, y: 0 }, data: { name: 'Borrow', description: 'Borrow a book' } },
  { id: 's', type: 'system', position: { x: 0, y: 200 }, data: { name: 'Library', custom: false, outside: 0 } },
  {
    id: 'c',
    type: 'classifier',
    position: { x: 400, y: 0 },
    data: {
      classifier: {
        key: 'c',
        pos: 'a0',
        nodeType: 'classifier',
        name: 'Book',
        kind: 'class',
        isAbstract: false,
        attributes: [],
        methods: [],
        literals: [],
      },
    },
  },
]

function renderNodes(selected: ReadonlySet<string>) {
  const doc = new Y.Doc()
  const diagramId = createDiagram(doc, { type: 'usecase', name: 'Library' })
  render(
    <DiagramContext.Provider value={{ doc, diagramId, snapshot: readDiagramSnapshot(doc, diagramId), canEdit: false }}>
      <TooltipProvider>
        <ReactFlowProvider>
          <div style={{ width: 800, height: 600 }}>
            <ReactFlow
              nodes={NODES.map((node) => ({ ...node, selected: selected.has(node.id) }))}
              edges={[]}
              nodeTypes={nodeTypes}
            />
          </div>
        </ReactFlowProvider>
      </TooltipProvider>
    </DiagramContext.Provider>,
  )
}

describe.each(['actor', 'usecase', 'system', 'classifier'])('%s node', (type) => {
  const id = NODES.find((node) => node.type === type)!.id

  it('shows the selection mark only while selected', () => {
    renderNodes(new Set([id]))
    expect(screen.getByTestId(`node-${type}`)).toHaveClass('uml-frame', 'uml-selected')
    for (const other of ['actor', 'usecase', 'system', 'classifier'].filter((name) => name !== type))
      expect(screen.getByTestId(`node-${other}`)).not.toHaveClass('uml-selected')
  })
})

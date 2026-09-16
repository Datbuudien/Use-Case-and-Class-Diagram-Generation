import type { ClassifierNodeSnapshot } from '@uml/diagram-core'
import { render, screen, within } from '@testing-library/react'
import { ReactFlow, ReactFlowProvider } from '@xyflow/react'
import { describe, expect, it } from 'vitest'
import type { ClassFlowNode } from '../canvas/flow-types'
import { nodeTypes } from '../canvas/registry'

function renderClassifier(classifier: Partial<ClassifierNodeSnapshot>) {
  const node: ClassFlowNode = {
    id: 'c',
    type: 'classifier',
    position: { x: 0, y: 0 },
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
        ...classifier,
      },
    },
  }
  render(
    <ReactFlowProvider>
      <div style={{ width: 800, height: 600 }}>
        <ReactFlow nodes={[node]} edges={[]} nodeTypes={nodeTypes} />
      </div>
    </ReactFlowProvider>,
  )
  return screen.getByTestId('node-classifier')
}

const compartment = (box: HTMLElement, name: string) => box.querySelector(`ul[aria-label="${name}"]`)

const member = { pos: 'a0', isStatic: false, isNullable: false, isDerived: false }

describe('ClassNode', () => {
  it('renders attributes and methods with UML notation', () => {
    const box = renderClassifier({
      attributes: [
        { ...member, key: '1', name: 'id', type: 'UUID', visibility: 'private' },
        { ...member, key: '2', name: 'subtitle', type: 'String', visibility: 'public', isNullable: true },
        { ...member, key: '3', name: 'total', type: 'decimal', visibility: 'protected', isDerived: true },
        {
          ...member,
          key: '4',
          name: 'MAX_COPIES',
          type: 'int',
          visibility: 'package',
          isStatic: true,
          defaultValue: '5',
        },
      ],
      methods: [
        {
          key: 'm1',
          pos: 'a0',
          name: 'find',
          returnType: 'List<Book>',
          visibility: 'public',
          isStatic: true,
          params: [{ name: 'year', type: 'int', isNullable: true }],
        },
        { key: 'm2', pos: 'a1', name: 'close', returnType: 'void', visibility: 'private', isStatic: false, params: [] },
      ],
    })
    const attributes = within(box).getAllByTestId('attribute')
    expect(attributes.map((item) => item.textContent)).toEqual([
      '- id: UUID',
      '+ subtitle: String?',
      '# /total: decimal',
      '~ MAX_COPIES: int = 5',
    ])
    expect(attributes[3]).toHaveClass('underline')
    expect(attributes[0]).not.toHaveClass('underline')
    const methods = within(box).getAllByTestId('method')
    expect(methods.map((item) => item.textContent)).toEqual(['+ find(year: int?): List<Book>', '- close(): void'])
    expect(methods[0]).toHaveClass('underline')
    expect(compartment(box, 'attributes')).not.toBeNull()
    expect(compartment(box, 'methods')).not.toBeNull()
    expect(compartment(box, 'literals')).toBeNull()
  })

  it('shows abstract classes in italics and interfaces with their stereotype', () => {
    const abstractBox = renderClassifier({ name: 'Item', isAbstract: true })
    expect(within(abstractBox).getByTestId('class-name')).toHaveClass('italic')
    expect(within(abstractBox).queryByText('«interface»')).toBeNull()
  })

  it('shows the interface stereotype without italics', () => {
    const box = renderClassifier({ name: 'Payable', kind: 'interface', isAbstract: true })
    expect(within(box).getByText('«interface»')).toBeInTheDocument()
    expect(within(box).getByTestId('class-name')).not.toHaveClass('italic')
  })

  it('renders an enumeration with a literals compartment only', () => {
    const box = renderClassifier({ name: 'Status', kind: 'enum', literals: ['AVAILABLE', 'LOST'] })
    expect(within(box).getByText('«enumeration»')).toBeInTheDocument()
    expect(
      within(box)
        .getAllByTestId('literal')
        .map((item) => item.textContent),
    ).toEqual(['AVAILABLE', 'LOST'])
    expect(compartment(box, 'attributes')).toBeNull()
    expect(compartment(box, 'methods')).toBeNull()
  })
})

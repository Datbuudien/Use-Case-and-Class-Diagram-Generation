import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { describe, expect, it } from 'vitest'
import type { RelationTool } from '../editor-store'
import { relationToolName } from './relation-tool'
import { RelationPicker } from './RelationPicker'

function Picker({ disabled = false }: { disabled?: boolean }) {
  const [tool, setTool] = useState<RelationTool>('auto')
  return <RelationPicker diagram="class" value={tool} onChange={setTool} disabled={disabled} />
}

const option = (tool: RelationTool) => screen.getByRole('option', { name: relationToolName(tool) })
const chosen = () => screen.getByRole('option', { selected: true })

describe('the relation list', () => {
  it('offers only what the open kind of diagram has', () => {
    render(<Picker />)
    expect(option('composition')).toBeInTheDocument()
    expect(screen.queryByRole('option', { name: relationToolName('include') })).toBeNull()
    expect(chosen()).toBe(option('auto'))
  })

  it('is one stop for Tab, and the arrow keys move the choice with the focus', async () => {
    const user = userEvent.setup()
    render(<Picker />)
    await user.tab()
    expect(option('auto')).toHaveFocus()

    await user.keyboard('{ArrowDown}')
    expect(chosen()).not.toBe(option('auto'))
    expect(chosen()).toHaveFocus()

    await user.keyboard('{Home}{ArrowUp}')
    expect(chosen()).toBe(option('auto'))
    await user.keyboard('{End}{ArrowDown}')
    expect(chosen()).toBe(screen.getAllByRole('option').at(-1))
  })

  it('takes a click without taking the focus from the canvas', async () => {
    const user = userEvent.setup()
    render(
      <>
        <button>canvas</button>
        <Picker />
      </>,
    )
    screen.getByText('canvas').focus()
    await user.click(option('inheritance'))
    expect(chosen()).toBe(option('inheritance'))
    expect(screen.getByText('canvas')).toHaveFocus()
  })

  it('shows a viewer the choice without letting it change', async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 })
    render(<Picker disabled />)
    await user.click(option('inheritance'))
    expect(chosen()).toBe(option('auto'))
    await user.tab()
    expect(option('auto')).not.toHaveFocus()
  })
})

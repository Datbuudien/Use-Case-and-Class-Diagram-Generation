import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { CheckField, CommitField } from './fields'

describe('CommitField', () => {
  it('commits on Enter and on blur, only when the value changed', async () => {
    const onCommit = vi.fn()
    const { rerender } = render(<CommitField label="name" value="title" onCommit={onCommit} />)
    const field = screen.getByLabelText('name')
    await userEvent.click(field)
    await userEvent.tab()
    expect(onCommit).not.toHaveBeenCalled()

    await userEvent.clear(field)
    await userEvent.type(field, 'subtitle{Enter}')
    expect(onCommit).toHaveBeenLastCalledWith('subtitle')
    rerender(<CommitField label="name" value="subtitle" onCommit={onCommit} />)

    await userEvent.type(field, 'X')
    await userEvent.tab()
    expect(onCommit).toHaveBeenLastCalledWith('subtitleX')
    expect(onCommit).toHaveBeenCalledTimes(2)
  })

  it('restores the document value on Escape without committing', async () => {
    const onCommit = vi.fn()
    render(<CommitField label="type" value="String" onCommit={onCommit} />)
    const field = screen.getByLabelText('type')
    await userEvent.type(field, 'Builder{Escape}')
    expect(onCommit).not.toHaveBeenCalled()
    expect(field).toHaveValue('String')
  })

  it('shows document changes while not editing, and a naming hint', () => {
    const { rerender } = render(<CommitField label="name" value="a" onCommit={vi.fn()} hint="Nên viết camelCase" />)
    rerender(<CommitField label="name" value="b" onCommit={vi.fn()} hint={null} />)
    expect(screen.getByLabelText('name')).toHaveValue('b')
    expect(screen.queryByText('Nên viết camelCase')).toBeNull()
  })

  it('multi-line fields add a line with Shift+Enter and commit with Enter', async () => {
    const onCommit = vi.fn()
    render(<CommitField label="description" multiline value="" onCommit={onCommit} />)
    const field = screen.getByLabelText('description')
    await userEvent.type(field, 'one{Shift>}{Enter}{/Shift}two{Enter}')
    expect(onCommit).toHaveBeenCalledWith('one\ntwo')
  })
})

describe('CheckField', () => {
  it('commits immediately', async () => {
    const onChange = vi.fn()
    render(<CheckField label="isStatic" checked={false} onChange={onChange} />)
    await userEvent.click(screen.getByLabelText('isStatic'))
    expect(onChange).toHaveBeenCalledWith(true)
  })
})

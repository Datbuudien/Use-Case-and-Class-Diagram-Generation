import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { isTypingTarget, shortcutFor, type ShortcutEvent } from './shortcuts'
import { useEditorShortcuts, type ShortcutHandlers } from './use-editor-shortcuts'

const key = (init: Partial<ShortcutEvent> & { key: string }): ShortcutEvent => ({
  ctrlKey: false,
  metaKey: false,
  shiftKey: false,
  altKey: false,
  target: document.body,
  ...init,
})

describe('shortcutFor', () => {
  it('maps the editor shortcuts', () => {
    expect(shortcutFor(key({ key: 'Delete' }))).toBe('delete')
    expect(shortcutFor(key({ key: 'Backspace' }))).toBe('delete')
    expect(shortcutFor(key({ key: 'z', ctrlKey: true }))).toBe('undo')
    expect(shortcutFor(key({ key: 'z', metaKey: true }))).toBe('undo')
    expect(shortcutFor(key({ key: 'Z', ctrlKey: true, shiftKey: true }))).toBe('redo')
    expect(shortcutFor(key({ key: 'y', ctrlKey: true }))).toBe('redo')
    expect(shortcutFor(key({ key: 'a', ctrlKey: true }))).toBe('selectAll')
    expect(shortcutFor(key({ key: 'Escape' }))).toBe('escape')
    expect(shortcutFor(key({ key: '?', shiftKey: true }))).toBe('help')
    expect(shortcutFor(key({ key: '?', ctrlKey: true }))).toBeNull()
    expect(shortcutFor(key({ key: 'v' }))).toBe('selectMode')
    // Ctrl+V stays the browser's paste.
    expect(shortcutFor(key({ key: 'v', ctrlKey: true }))).toBeNull()
    expect(shortcutFor(key({ key: 'a' }))).toBeNull()
    expect(shortcutFor(key({ key: 'z', ctrlKey: true, altKey: true }))).toBeNull()
    expect(shortcutFor(key({ key: 'd', ctrlKey: true }))).toBeNull()
  })

  it('ignores every shortcut while typing in a field, editable content, a dialog or a menu', () => {
    const input = document.createElement('input')
    const textarea = document.createElement('textarea')
    const select = document.createElement('select')
    const editable = document.createElement('div')
    editable.setAttribute('contenteditable', 'true')
    const dialog = document.createElement('div')
    dialog.setAttribute('role', 'dialog')
    const button = document.createElement('button')
    dialog.append(button)
    for (const target of [input, textarea, select, editable, button]) {
      expect(isTypingTarget(target)).toBe(true)
      for (const event of [
        key({ key: 'Backspace', target }),
        key({ key: 'Delete', target }),
        key({ key: 'z', ctrlKey: true, target }),
        key({ key: 'a', ctrlKey: true, target }),
        key({ key: 'Escape', target }),
        key({ key: '?', shiftKey: true, target }),
      ]) {
        expect(shortcutFor(event)).toBeNull()
      }
    }
    expect(isTypingTarget(document.body)).toBe(false)
    expect(isTypingTarget(null)).toBe(false)
  })
})

function ShortcutProbe({ handlers }: { handlers: ShortcutHandlers }) {
  useEditorShortcuts(handlers)
  return <input aria-label="field" />
}

describe('useEditorShortcuts', () => {
  it('runs the handler from the canvas but not from a focused input', () => {
    const handlers = {
      delete: vi.fn(),
      undo: vi.fn(),
      redo: vi.fn(),
      selectAll: vi.fn(),
      escape: vi.fn(),
      help: vi.fn(),
      selectMode: vi.fn(),
    }
    const { unmount } = render(<ShortcutProbe handlers={handlers} />)
    fireEvent.keyDown(screen.getByLabelText('field'), { key: 'Backspace' })
    fireEvent.keyDown(screen.getByLabelText('field'), { key: 'z', ctrlKey: true })
    expect(handlers.delete).not.toHaveBeenCalled()
    expect(handlers.undo).not.toHaveBeenCalled()
    fireEvent.keyDown(document.body, { key: 'Delete' })
    fireEvent.keyDown(document.body, { key: 'y', ctrlKey: true })
    expect(handlers.delete).toHaveBeenCalledOnce()
    expect(handlers.redo).toHaveBeenCalledOnce()
    unmount()
    fireEvent.keyDown(document.body, { key: 'Delete' })
    expect(handlers.delete).toHaveBeenCalledOnce()
  })
})

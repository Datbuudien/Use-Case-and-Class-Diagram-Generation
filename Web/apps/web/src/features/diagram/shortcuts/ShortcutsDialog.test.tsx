import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it } from 'vitest'
import { messages } from '@/messages/vi'
import { useEditorStore } from '../editor-store'
import { ShortcutsDialog } from './ShortcutsDialog'
import { SHORTCUT_ROWS } from './shortcuts'

beforeEach(() => useEditorStore.setState({ shortcutsOpen: false }))

describe('ShortcutsDialog', () => {
  it('stays out of the way until it is opened', () => {
    render(<ShortcutsDialog />)
    expect(screen.queryByTestId('shortcuts-dialog')).toBeNull()
  })

  it('lists every shortcut with the keys that trigger it', () => {
    useEditorStore.setState({ shortcutsOpen: true })
    render(<ShortcutsDialog />)

    const dialog = screen.getByTestId('shortcuts-dialog')
    expect(dialog).toHaveTextContent(messages.shortcuts.title)
    const rows = within(dialog).getAllByRole('row').slice(1)
    expect(rows).toHaveLength(SHORTCUT_ROWS.length)
    for (const row of SHORTCUT_ROWS) {
      expect(dialog).toHaveTextContent(messages.shortcuts.keys[row])
      expect(dialog).toHaveTextContent(messages.shortcuts.actions[row])
    }
  })

  it('closes from its own button', async () => {
    useEditorStore.setState({ shortcutsOpen: true })
    const user = userEvent.setup()
    render(<ShortcutsDialog />)

    await user.click(screen.getByRole('button', { name: messages.shortcuts.close }))
    expect(useEditorStore.getState().shortcutsOpen).toBe(false)
  })
})

// Editor keyboard shortcuts. They never fire while the user types in a field, a menu or a dialog.

export type ShortcutAction = 'delete' | 'undo' | 'redo' | 'selectAll' | 'escape' | 'help' | 'selectMode'

/**
 * What the keyboard map lists, in the order it is shown. Those up to `selectMode` are handled here; the rest are the
 * behaviour of React Flow and of the form fields, listed so the map is the whole truth about the keyboard.
 */
export const SHORTCUT_ROWS = [
  'undo',
  'redo',
  'selectAll',
  'delete',
  'escape',
  'help',
  'selectMode',
  'rename',
  'commit',
  'newline',
  'multiSelect',
  'boxSelect',
  'edgeMenu',
] as const

export type ShortcutRow = (typeof SHORTCUT_ROWS)[number]

export type ShortcutEvent = Pick<KeyboardEvent, 'key' | 'ctrlKey' | 'metaKey' | 'shiftKey' | 'altKey' | 'target'>

const TYPING_TAGS = new Set(['INPUT', 'TEXTAREA', 'SELECT'])

/** True for text fields, editable content, and anything inside a dialog, a menu or a listbox. */
export function isTypingTarget(target: EventTarget | null): boolean {
  if (!(target instanceof Element)) return false
  if (TYPING_TAGS.has(target.tagName)) return true
  if (target instanceof HTMLElement && target.isContentEditable) return true
  return target.closest('[contenteditable="true"], [role="dialog"], [role="menu"], [role="listbox"]') !== null
}

export function shortcutFor(event: ShortcutEvent): ShortcutAction | null {
  if (event.altKey || isTypingTarget(event.target)) return null
  const modifier = event.ctrlKey || event.metaKey
  if (!modifier) {
    if (event.key === 'Delete' || event.key === 'Backspace') return 'delete'
    if (event.key === 'Escape') return 'escape'
    // '?' is Shift+/ on the usual layouts, so the key itself is what to look at, not the modifier.
    if (event.key === '?') return 'help'
    if (event.key === 'v' || event.key === 'V') return event.shiftKey ? null : 'selectMode'
    return null
  }
  const key = event.key.toLowerCase()
  if (key === 'z') return event.shiftKey ? 'redo' : 'undo'
  if (key === 'y' && !event.shiftKey) return 'redo'
  if (key === 'a' && !event.shiftKey) return 'selectAll'
  return null
}

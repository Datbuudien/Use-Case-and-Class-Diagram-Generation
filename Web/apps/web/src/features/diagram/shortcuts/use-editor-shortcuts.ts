import { useEffect, useRef } from 'react'
import { shortcutFor, type ShortcutAction } from './shortcuts'

export type ShortcutHandlers = Record<ShortcutAction, () => void>

/** Listens on the window while mounted; always calls the latest handlers without re-subscribing. */
export function useEditorShortcuts(handlers: ShortcutHandlers, enabled = true): void {
  const latest = useRef(handlers)
  useEffect(() => {
    latest.current = handlers
  })
  useEffect(() => {
    if (!enabled) return
    const onKeyDown = (event: KeyboardEvent) => {
      const action = shortcutFor(event)
      if (!action) return
      event.preventDefault()
      latest.current[action]()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [enabled])
}

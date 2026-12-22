// A yes/no preference of this browser, such as a collapsed side panel. It never leaves the browser and says nothing
// about the project, so losing it (private window, storage blocked) only brings the default back.
import { useCallback, useState } from 'react'

export function readFlag(key: string, fallback: boolean): boolean {
  try {
    const stored = window.localStorage.getItem(key)
    return stored === null ? fallback : stored === '1'
  } catch {
    // Storage can be blocked: the default still works.
    return fallback
  }
}

export function writeFlag(key: string, value: boolean): void {
  try {
    window.localStorage.setItem(key, value ? '1' : '0')
  } catch {
    // Not remembered, but it still holds for this visit.
  }
}

/** Like `useState` for a flag that is remembered under `key`. */
export function useStoredFlag(key: string, fallback: boolean): [boolean, (value: boolean) => void] {
  const [value, setValue] = useState(() => readFlag(key, fallback))
  const store = useCallback(
    (next: boolean) => {
      setValue(next)
      writeFlag(key, next)
    },
    [key],
  )
  return [value, store]
}

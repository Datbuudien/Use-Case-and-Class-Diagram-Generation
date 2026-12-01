import { useCallback, useSyncExternalStore } from 'react'
import { readScheme, setScheme, subscribeColorScheme, type ColorScheme } from './color-scheme'

/** The colour mode of the page and a way to switch between light and dark. */
export function useColorScheme(): { scheme: ColorScheme; toggle: () => void } {
  const scheme = useSyncExternalStore(subscribeColorScheme, readScheme, () => 'light' as const)
  const toggle = useCallback(() => setScheme(readScheme() === 'dark' ? 'light' : 'dark'), [])
  return { scheme, toggle }
}

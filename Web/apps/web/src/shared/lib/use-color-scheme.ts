import { useCallback, useSyncExternalStore } from 'react'
import {
  readPreference,
  resolveScheme,
  setPreference,
  subscribeColorScheme,
  type ColorScheme,
  type ColorSchemePreference,
} from './color-scheme'

const NEXT: Record<ColorSchemePreference, ColorSchemePreference> = { system: 'light', light: 'dark', dark: 'system' }

/** The colour-mode choice, the mode it resolves to, and a way to step through system → light → dark. */
export function useColorScheme(): {
  preference: ColorSchemePreference
  scheme: ColorScheme
  cycle: () => void
} {
  const preference = useSyncExternalStore(subscribeColorScheme, readPreference, () => 'system' as const)
  const scheme = useSyncExternalStore(
    subscribeColorScheme,
    () => resolveScheme(readPreference()),
    () => 'light' as const,
  )
  const cycle = useCallback(() => setPreference(NEXT[readPreference()]), [])
  return { preference, scheme, cycle }
}

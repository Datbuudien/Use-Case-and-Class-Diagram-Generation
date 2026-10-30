// Light/dark mode of the page. The default follows the operating system; a choice made with the header toggle is
// remembered in this browser only. The `.dark` class on <html> is what the stylesheet keys on (index.css).

export type ColorSchemePreference = 'system' | 'light' | 'dark'
export type ColorScheme = 'light' | 'dark'

const STORAGE_KEY = 'uml-color-scheme'
const DARK_QUERY = '(prefers-color-scheme: dark)'

const listeners = new Set<() => void>()

const isPreference = (value: unknown): value is ColorSchemePreference =>
  value === 'system' || value === 'light' || value === 'dark'

export function readPreference(): ColorSchemePreference {
  try {
    const stored = window.localStorage.getItem(STORAGE_KEY)
    return isPreference(stored) ? stored : 'system'
  } catch {
    // Storage can be blocked (private window, site data off): the system setting is still a sound default.
    return 'system'
  }
}

const systemScheme = (): ColorScheme =>
  typeof window.matchMedia === 'function' && window.matchMedia(DARK_QUERY).matches ? 'dark' : 'light'

export const resolveScheme = (preference: ColorSchemePreference): ColorScheme =>
  preference === 'system' ? systemScheme() : preference

function apply(): void {
  const scheme = resolveScheme(readPreference())
  const root = document.documentElement
  root.classList.toggle('dark', scheme === 'dark')
  root.style.colorScheme = scheme
  for (const listener of listeners) listener()
}

export function setPreference(preference: ColorSchemePreference): void {
  try {
    if (preference === 'system') window.localStorage.removeItem(STORAGE_KEY)
    else window.localStorage.setItem(STORAGE_KEY, preference)
  } catch {
    // Not remembered, but the page still switches for this visit.
  }
  apply()
}

/** Applies the stored choice once at start-up and keeps following the system while the choice is "system". */
export function initColorScheme(): void {
  apply()
  if (typeof window.matchMedia === 'function') window.matchMedia(DARK_QUERY).addEventListener('change', apply)
}

export function subscribeColorScheme(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

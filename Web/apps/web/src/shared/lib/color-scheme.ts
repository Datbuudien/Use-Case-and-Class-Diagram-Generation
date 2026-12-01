// Light/dark mode of the page. Light is the default, whatever the operating system prefers: the soft light canvas is
// the look of the product; the header toggle switches to dark, and that choice is remembered in this browser only.
// The `.dark` class on <html> is what the stylesheet keys on (index.css).

export type ColorScheme = 'light' | 'dark'

const STORAGE_KEY = 'uml-color-scheme'

const listeners = new Set<() => void>()

export function readScheme(): ColorScheme {
  try {
    // Anything but an explicit "dark" — nothing stored, a value of an older version ("system"), a damaged one — is light.
    return window.localStorage.getItem(STORAGE_KEY) === 'dark' ? 'dark' : 'light'
  } catch {
    // Storage can be blocked (private window, site data off): the default still holds.
    return 'light'
  }
}

function apply(): void {
  const scheme = readScheme()
  const root = document.documentElement
  root.classList.toggle('dark', scheme === 'dark')
  root.style.colorScheme = scheme
  for (const listener of listeners) listener()
}

export function setScheme(scheme: ColorScheme): void {
  try {
    if (scheme === 'light') window.localStorage.removeItem(STORAGE_KEY)
    else window.localStorage.setItem(STORAGE_KEY, scheme)
  } catch {
    // Not remembered, but the page still switches for this visit.
  }
  apply()
}

/** Applies the stored choice once at start-up, before the first render. */
export function initColorScheme(): void {
  apply()
}

export function subscribeColorScheme(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

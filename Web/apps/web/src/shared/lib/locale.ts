// Language of the interface. Vietnamese is the default; a choice made with the language switch is remembered in
// this browser only. Every string is picked once at start-up (messages/index.ts), so a switch reloads the page — it
// is offered outside the editor only, where a reload loses nothing.

export type Locale = 'vi' | 'en'

const STORAGE_KEY = 'uml-locale'

const isLocale = (value: unknown): value is Locale => value === 'vi' || value === 'en'

export function readLocale(): Locale {
  try {
    const stored = window.localStorage.getItem(STORAGE_KEY)
    return isLocale(stored) ? stored : 'vi'
  } catch {
    // Storage can be blocked (private window, site data off): the default language still works.
    return 'vi'
  }
}

/** The language of this page load. */
export const locale: Locale = readLocale()

/** For Intl formatters, so dates and numbers read the way the rest of the page does. */
export const localeTag = locale === 'en' ? 'en-US' : 'vi-VN'

/** Remembers the choice and reloads into it; nothing happens when the choice cannot be remembered. */
export function setLocale(next: Locale): void {
  if (next === locale) return
  try {
    if (next === 'vi') window.localStorage.removeItem(STORAGE_KEY)
    else window.localStorage.setItem(STORAGE_KEY, next)
  } catch {
    // Without storage the reload would come back in the old language, so stay put.
    return
  }
  window.location.reload()
}

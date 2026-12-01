import { afterEach, describe, expect, it, vi } from 'vitest'
import { initColorScheme, readScheme, setScheme, subscribeColorScheme } from './color-scheme'

const isDark = () => document.documentElement.classList.contains('dark')

function systemPrefersDark(dark: boolean) {
  vi.stubGlobal(
    'matchMedia',
    vi.fn(() => ({ matches: dark, addEventListener: vi.fn(), removeEventListener: vi.fn() })),
  )
}

afterEach(() => {
  window.localStorage.clear()
  document.documentElement.classList.remove('dark')
  vi.unstubAllGlobals()
})

describe('color scheme', () => {
  it('starts light, even when the system prefers dark', () => {
    systemPrefersDark(true)
    initColorScheme()
    expect(readScheme()).toBe('light')
    expect(isDark()).toBe(false)
    expect(document.documentElement.style.colorScheme).toBe('light')
  })

  it('remembers dark, and forgets the choice when going back to light', () => {
    setScheme('dark')
    expect(isDark()).toBe(true)
    expect(window.localStorage.getItem('uml-color-scheme')).toBe('dark')
    initColorScheme()
    expect(isDark()).toBe(true)

    setScheme('light')
    expect(isDark()).toBe(false)
    expect(window.localStorage.getItem('uml-color-scheme')).toBeNull()
  })

  it('tells subscribers when the mode changes', () => {
    const listener = vi.fn()
    const unsubscribe = subscribeColorScheme(listener)
    setScheme('dark')
    expect(listener).toHaveBeenCalledTimes(1)
    unsubscribe()
    setScheme('light')
    expect(listener).toHaveBeenCalledTimes(1)
  })

  it('reads a value it does not know, or one an older version stored, as light', () => {
    for (const stored of ['sepia', 'system']) {
      window.localStorage.setItem('uml-color-scheme', stored)
      initColorScheme()
      expect(readScheme()).toBe('light')
      expect(isDark()).toBe(false)
    }
  })
})

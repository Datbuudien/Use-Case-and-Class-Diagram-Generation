import { afterEach, describe, expect, it, vi } from 'vitest'
import { initColorScheme, readPreference, setPreference, subscribeColorScheme } from './color-scheme'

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
  it('follows the system until a choice is made', () => {
    systemPrefersDark(true)
    initColorScheme()
    expect(readPreference()).toBe('system')
    expect(isDark()).toBe(true)
  })

  it('remembers an explicit choice over the system setting, and forgets it on "system"', () => {
    systemPrefersDark(true)
    setPreference('light')
    expect(isDark()).toBe(false)
    expect(readPreference()).toBe('light')

    setPreference('system')
    expect(window.localStorage.getItem('uml-color-scheme')).toBeNull()
    expect(isDark()).toBe(true)
  })

  it('tells subscribers when the mode changes', () => {
    const listener = vi.fn()
    const unsubscribe = subscribeColorScheme(listener)
    setPreference('dark')
    expect(listener).toHaveBeenCalledTimes(1)
    unsubscribe()
    setPreference('light')
    expect(listener).toHaveBeenCalledTimes(1)
  })

  it('ignores a stored value it does not know', () => {
    window.localStorage.setItem('uml-color-scheme', 'sepia')
    expect(readPreference()).toBe('system')
  })
})

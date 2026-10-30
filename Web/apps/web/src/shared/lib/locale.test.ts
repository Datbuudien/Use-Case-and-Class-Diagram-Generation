import { afterEach, describe, expect, it } from 'vitest'
import { readLocale } from './locale'

afterEach(() => window.localStorage.clear())

describe('readLocale', () => {
  it('defaults to Vietnamese', () => {
    expect(readLocale()).toBe('vi')
  })

  it('returns a remembered choice and ignores anything else', () => {
    window.localStorage.setItem('uml-locale', 'en')
    expect(readLocale()).toBe('en')
    window.localStorage.setItem('uml-locale', 'fr')
    expect(readLocale()).toBe('vi')
  })
})

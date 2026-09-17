import { describe, expect, it } from 'vitest'
import { messages } from '@/messages/vi'
import { isBlank, namingHint } from './naming-hints'

describe('naming hints', () => {
  it('warn about broken conventions without blocking', () => {
    expect(namingHint('classifier', 'BookCopy')).toBeNull()
    expect(namingHint('classifier', 'book copy')).toBe(messages.naming.pascal)
    expect(namingHint('attribute', 'dueDate')).toBeNull()
    expect(namingHint('attribute', 'DueDate')).toBe(messages.naming.camel)
    expect(namingHint('staticAttribute', 'MAX_LOANS')).toBeNull()
    expect(namingHint('staticAttribute', 'maxLoans')).toBe(messages.naming.upper)
    expect(namingHint('method', 'renew')).toBeNull()
    expect(namingHint('param', 'Days')).toBe(messages.naming.camel)
    expect(namingHint('literal', 'lost')).toBe(messages.naming.upper)
    expect(namingHint('free', 'Pay Fine!')).toBeNull()
  })

  it('leave blank names to the blocking check', () => {
    expect(namingHint('classifier', '  ')).toBeNull()
    expect(isBlank('  ')).toBe(true)
    expect(isBlank(' a ')).toBe(false)
  })
})

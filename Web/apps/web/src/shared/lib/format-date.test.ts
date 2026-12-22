import { describe, expect, it } from 'vitest'
import { messages } from '@/messages'
import { formatRelative } from './format-date'

const NOW = Date.parse('2026-09-20T12:00:00Z')
const MINUTE = 60_000
const ago = (milliseconds: number) => formatRelative(new Date(NOW - milliseconds).toISOString(), NOW)

describe('formatRelative', () => {
  it('counts in the largest unit that has passed', () => {
    expect(ago(20_000)).toBe(messages.app.justNow)
    expect(ago(5 * MINUTE)).toBe('5 phút trước')
    expect(ago(3 * 60 * MINUTE + 59 * MINUTE)).toBe('3 giờ trước')
    expect(ago(6 * 24 * 60 * MINUTE)).toBe('6 ngày trước')
  })

  it('writes yesterday so that it can follow another word', () => {
    expect(ago(25 * 60 * MINUTE)).toBe('hôm qua')
  })

  it('names the date once a count of days says nothing', () => {
    expect(ago(40 * 24 * 60 * MINUTE)).toContain('2026')
  })

  it('does not tell the future when the clocks of the server and the browser differ', () => {
    expect(ago(-30_000)).toBe(messages.app.justNow)
  })
})

import { describe, expect, it } from 'vitest'
import { formatPercent, formatSeconds, formatSecondsTick, NO_VALUE } from './format-number'

describe('format-number', () => {
  it('shows a model latency in seconds with one decimal', () => {
    expect(formatSeconds(82_800)).toBe('82,8')
    expect(formatSeconds(1000)).toBe('1,0')
  })

  it('keeps two decimals under a second, so a fast answer does not round to the same figure as another', () => {
    expect(formatSeconds(48)).toBe('0,05')
    expect(formatSeconds(120)).toBe('0,12')
  })

  it('keeps neighbouring axis ticks apart at any scale', () => {
    expect([0, 15, 30, 45, 60].map(formatSecondsTick)).toEqual(['0', '0,015', '0,03', '0,045', '0,06'])
    expect(formatSecondsTick(177_600)).toBe('178')
  })

  it('shows a dash, never 0, for a figure that does not exist', () => {
    expect(formatSeconds(null)).toBe(NO_VALUE)
    expect(formatPercent(null)).toBe(NO_VALUE)
    expect(formatPercent(0.441)).toBe('44,1%')
  })
})

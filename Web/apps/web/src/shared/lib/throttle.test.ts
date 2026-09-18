import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { throttle } from './throttle'

describe('throttle', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  it('lets the first call through immediately', () => {
    const fn = vi.fn()
    throttle(fn, 50)('a')
    expect(fn).toHaveBeenCalledExactlyOnceWith('a')
  })

  it('collapses a burst and still delivers the last arguments', () => {
    const fn = vi.fn()
    const send = throttle(fn, 50)
    send(1)
    send(2)
    send(3)
    expect(fn).toHaveBeenCalledExactlyOnceWith(1)
    vi.advanceTimersByTime(50)
    expect(fn).toHaveBeenCalledTimes(2)
    expect(fn).toHaveBeenLastCalledWith(3)
  })

  it('calls through again once the window has passed', () => {
    const fn = vi.fn()
    const send = throttle(fn, 50)
    send('a')
    vi.advanceTimersByTime(60)
    send('b')
    expect(fn).toHaveBeenCalledTimes(2)
    expect(fn).toHaveBeenLastCalledWith('b')
  })

  it('drops the pending call when cancelled', () => {
    const fn = vi.fn()
    const send = throttle(fn, 50)
    send('a')
    send('b')
    send.cancel()
    vi.advanceTimersByTime(100)
    expect(fn).toHaveBeenCalledExactlyOnceWith('a')
  })
})

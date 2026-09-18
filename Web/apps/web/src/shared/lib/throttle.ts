export type Throttled<A extends unknown[]> = ((...args: A) => void) & { cancel: () => void }

/**
 * Calls `fn` at most once per `waitMs`, with the first call going through immediately and the last arguments of a
 * burst always arriving (trailing edge). Losing the trailing call would leave a remote cursor stopped where the
 * pointer happened to be when the window opened, not where it came to rest.
 */
export function throttle<A extends unknown[]>(fn: (...args: A) => void, waitMs: number): Throttled<A> {
  let last = Number.NEGATIVE_INFINITY
  let timer: ReturnType<typeof setTimeout> | undefined
  let pending: A | undefined

  const run = (args: A) => {
    last = Date.now()
    fn(...args)
  }

  const throttled = (...args: A) => {
    const remaining = waitMs - (Date.now() - last)
    if (remaining <= 0) {
      if (timer !== undefined) {
        clearTimeout(timer)
        timer = undefined
        pending = undefined
      }
      run(args)
      return
    }
    pending = args
    timer ??= setTimeout(() => {
      timer = undefined
      const queued = pending
      pending = undefined
      if (queued) run(queued)
    }, remaining)
  }

  throttled.cancel = () => {
    if (timer !== undefined) clearTimeout(timer)
    timer = undefined
    pending = undefined
  }

  return throttled
}

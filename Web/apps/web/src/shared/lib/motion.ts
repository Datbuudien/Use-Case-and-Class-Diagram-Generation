/** Whether the system asks for less motion. Without `matchMedia` (tests) nothing asks for it. */
export const prefersReducedMotion = (): boolean =>
  window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false

/** How long a movement driven by a script takes: no time at all for somebody who asked for less motion. */
export const motionMs = (duration: number): number => (prefersReducedMotion() ? 0 : duration)

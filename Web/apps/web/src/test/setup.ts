import '@testing-library/jest-dom/vitest'
import { cleanup, configure } from '@testing-library/react'
import { afterEach } from 'vitest'

afterEach(() => cleanup())

// Testing Library waits one second by default. Importing a file lays the diagram out with ELK, and while the whole
// suite runs in parallel that has taken longer than a second on this machine — a slow machine is not a failed
// assertion, so the deadline is generous; nothing waits for it when the expectation is already true.
configure({ asyncUtilTimeout: 5000 })

// React Flow measures nodes with ResizeObserver and reads the viewport transform with DOMMatrixReadOnly;
// jsdom implements neither.
class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}

class DOMMatrixReadOnlyStub {
  m22: number
  constructor(transform?: string) {
    const scale = transform?.match(/scale\(([\d.]+)\)/)?.[1]
    this.m22 = scale === undefined ? 1 : Number(scale)
  }
}

globalThis.ResizeObserver ??= ResizeObserverStub
globalThis.DOMMatrixReadOnly ??= DOMMatrixReadOnlyStub as unknown as typeof DOMMatrixReadOnly

// The admin dashboard scrolls the quota editor into view when an account is picked; jsdom does not scroll.
Element.prototype.scrollIntoView ??= function scrollIntoView() {}

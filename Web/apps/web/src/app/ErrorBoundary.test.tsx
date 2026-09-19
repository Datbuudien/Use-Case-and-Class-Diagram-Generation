import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { messages } from '@/messages/vi'
import { ErrorBoundary } from './ErrorBoundary'

/** React writes the caught error to the console itself; the test has its own assertions for it. */
beforeEach(() => vi.spyOn(console, 'error').mockImplementation(() => {}))
afterEach(() => vi.restoreAllMocks())

function Boom({ fail, label = 'nội dung' }: { fail: boolean; label?: string }) {
  if (fail) throw new Error('canvas exploded')
  return <p>{label}</p>
}

describe('ErrorBoundary', () => {
  it('shows the children while nothing is wrong', () => {
    render(
      <ErrorBoundary>
        <Boom fail={false} />
      </ErrorBoundary>,
    )
    expect(screen.getByText('nội dung')).toBeInTheDocument()
    expect(screen.queryByTestId('error-fallback')).toBeNull()
  })

  it('replaces a subtree that throws with the fallback, and reports the error', () => {
    const onError = vi.fn()
    render(
      <ErrorBoundary onError={onError}>
        <Boom fail />
      </ErrorBoundary>,
    )

    const fallback = screen.getByTestId('error-fallback')
    expect(fallback).toHaveAttribute('role', 'alert')
    expect(fallback).toHaveTextContent(messages.boundary.title)
    expect(fallback).toHaveTextContent(messages.boundary.description)
    // The message is kept for the developer, behind a fold, not presented as the explanation.
    expect(screen.getByText('canvas exploded')).toBeInTheDocument()
    expect(onError).toHaveBeenCalledOnce()
    expect(onError.mock.calls[0]?.[0]).toBeInstanceOf(Error)
    expect(console.error).toHaveBeenCalled()
  })

  it('mounts the children again when the fallback is retried', async () => {
    function Retryable() {
      const [fail, setFail] = useState(true)
      return (
        <>
          <button type="button" onClick={() => setFail(false)}>
            sửa xong
          </button>
          <ErrorBoundary>
            <Boom fail={fail} />
          </ErrorBoundary>
        </>
      )
    }
    const user = userEvent.setup()
    render(<Retryable />)
    expect(screen.getByTestId('error-fallback')).toBeInTheDocument()

    // Retrying while the cause is still there keeps the fallback rather than looping.
    await user.click(screen.getByRole('button', { name: messages.boundary.retry }))
    expect(screen.getByTestId('error-fallback')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'sửa xong' }))
    await user.click(screen.getByRole('button', { name: messages.boundary.retry }))
    expect(screen.getByText('nội dung')).toBeInTheDocument()
    expect(screen.queryByTestId('error-fallback')).toBeNull()
  })

  it('drops the error when the reset key changes, so moving to another view recovers on its own', () => {
    const { rerender } = render(
      <ErrorBoundary resetKey="d1">
        <Boom fail />
      </ErrorBoundary>,
    )
    expect(screen.getByTestId('error-fallback')).toBeInTheDocument()

    rerender(
      <ErrorBoundary resetKey="d2">
        <Boom fail={false} label="sơ đồ khác" />
      </ErrorBoundary>,
    )
    expect(screen.getByText('sơ đồ khác')).toBeInTheDocument()
  })

  it('uses a fallback given by the caller', () => {
    render(
      <ErrorBoundary fallback={(error) => <p>hỏng: {error.message}</p>}>
        <Boom fail />
      </ErrorBoundary>,
    )
    expect(screen.getByText('hỏng: canvas exploded')).toBeInTheDocument()
    expect(screen.queryByTestId('error-fallback')).toBeNull()
  })
})

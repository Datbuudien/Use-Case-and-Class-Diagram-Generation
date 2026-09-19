// A crash inside one part of the editor should not take the whole page with it. The router has its own error
// element for a route that fails to load; this one is for a subtree that throws while rendering, and it keeps
// everything around it — the tabs, the toolbar, the connection to the document — alive.
import { Component, type ErrorInfo, type ReactNode } from 'react'
import { messages } from '@/messages/vi'
import { Button } from '@/shared/ui/button'

export type ErrorBoundaryProps = {
  children: ReactNode
  /** Rendered instead of the default fallback; `retry` mounts the children again. */
  fallback?: (error: Error, retry: () => void) => ReactNode
  /** Changing this value drops a caught error, so leaving the broken view (another tab) recovers on its own. */
  resetKey?: unknown
  onError?: (error: Error, info: ErrorInfo) => void
}

type ErrorBoundaryState = { error: Error | null }

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  override state: ErrorBoundaryState = { error: null }

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { error }
  }

  override componentDidUpdate(previous: ErrorBoundaryProps) {
    if (this.state.error !== null && previous.resetKey !== this.props.resetKey) this.setState({ error: null })
  }

  override componentDidCatch(error: Error, info: ErrorInfo) {
    // Nothing is sent anywhere: the console is where a bug like this is read during development.
    console.error(error, info.componentStack)
    this.props.onError?.(error, info)
  }

  private readonly retry = () => this.setState({ error: null })

  override render() {
    const { error } = this.state
    if (!error) return this.props.children
    if (this.props.fallback) return this.props.fallback(error, this.retry)
    return <ErrorFallback error={error} onRetry={this.retry} />
  }
}

/** What the user is told, and the two ways out: mount the view again, or reload the page. */
export function ErrorFallback({ error, onRetry }: { error: Error; onRetry: () => void }) {
  return (
    <div role="alert" data-testid="error-fallback" className="flex min-h-0 flex-1 items-center justify-center p-6">
      <div className="flex max-w-md flex-col items-start gap-3">
        <h2 className="text-sm font-semibold">{messages.boundary.title}</h2>
        <p className="text-sm text-muted-foreground">{messages.boundary.description}</p>
        <details className="w-full text-xs text-muted-foreground">
          <summary className="cursor-pointer">{messages.boundary.details}</summary>
          <p className="mt-1 font-mono break-words">{error.message}</p>
        </details>
        <div className="flex gap-2">
          <Button size="sm" variant="outline" onClick={onRetry}>
            {messages.boundary.retry}
          </Button>
          <Button size="sm" variant="ghost" onClick={() => window.location.reload()}>
            {messages.boundary.reload}
          </Button>
        </div>
      </div>
    </div>
  )
}

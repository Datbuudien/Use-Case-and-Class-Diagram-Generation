import { isRouteErrorResponse, Link, useRouteError } from 'react-router'
import { messages } from '@/messages/vi'

export function RouteError() {
  const error = useRouteError()
  const text =
    error === undefined || (isRouteErrorResponse(error) && error.status === 404)
      ? messages.app.notFound
      : messages.app.unexpectedError
  return (
    <main className="flex min-h-svh flex-col items-center justify-center gap-4 p-6 text-center">
      <p className="text-muted-foreground">{text}</p>
      <Link className="text-sm underline underline-offset-4" to="/">
        {messages.app.backHome}
      </Link>
    </main>
  )
}

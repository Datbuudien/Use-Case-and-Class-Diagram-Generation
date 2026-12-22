import { FileQuestion, TriangleAlert } from 'lucide-react'
import { isRouteErrorResponse, Link, useRouteError } from 'react-router'
import { messages } from '@/messages'
import { BrandMark } from '@/shared/ui/brand-mark'
import { Button } from '@/shared/ui/button'

export function RouteError() {
  const error = useRouteError()
  const missing = error === undefined || (isRouteErrorResponse(error) && error.status === 404)
  const Icon = missing ? FileQuestion : TriangleAlert
  return (
    <main className="flex min-h-svh flex-col items-center justify-center gap-5 p-6 text-center">
      <BrandMark />
      <Icon aria-hidden className="text-muted-foreground size-10" strokeWidth={1.5} />
      <p className="text-sm font-medium">{missing ? messages.app.notFound : messages.app.unexpectedError}</p>
      <Button asChild variant="outline">
        <Link to="/">{messages.app.backHome}</Link>
      </Button>
    </main>
  )
}

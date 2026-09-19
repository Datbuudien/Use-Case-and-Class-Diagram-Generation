import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { StrictMode, type ReactNode } from 'react'
import { createMemoryRouter, RouterProvider, type RouteObject } from 'react-router'
import { Toaster } from 'sonner'

/**
 * Mounts something the way the application mounts it: a query client that does not retry (a failed call is a result
 * the test wants to see, not something to repeat), a router, because anything on the dashboard links somewhere, and
 * the toaster, since a good part of what the app says after an action is said there.
 */
export function renderRoutes(routes: RouteObject[], path = '/', { strict = false } = {}) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  const tree = (
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
      <Toaster />
    </QueryClientProvider>
  )
  // `strict` mounts the way the browser does in development, where every effect runs twice: the way to catch an
  // effect that may only ever happen once.
  render(strict ? <StrictMode>{tree}</StrictMode> : tree)
  // `setup()` installs its own clipboard; a test that needs another one replaces it after this call.
  return { user: userEvent.setup(), router, queryClient }
}

/** One component under a catch-all route, for components that only need `Link` and `useNavigate` to work. */
export const renderWithProviders = (ui: ReactNode, path = '/') => renderRoutes([{ path: '*', element: ui }], path)

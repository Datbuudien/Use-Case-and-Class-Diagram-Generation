import { createBrowserRouter, Navigate, type RouteObject } from 'react-router'
import { HomePage } from '@/pages/HomePage'
import { RouteError } from './RouteError'
import { RouteLoading } from './RouteLoading'

// The playground runs the editor on a local document; it only exists in development builds.
const playgroundRoutes: RouteObject[] = import.meta.env.DEV
  ? [
      { index: true, element: <Navigate to="/playground" replace /> },
      {
        path: 'playground',
        lazy: async () => ({ Component: (await import('@/pages/PlaygroundPage')).PlaygroundPage }),
      },
    ]
  : [{ index: true, Component: HomePage }]

export const router = createBrowserRouter([
  {
    path: '/',
    ErrorBoundary: RouteError,
    // Shown while a lazy route (the editor) loads on the first navigation.
    HydrateFallback: RouteLoading,
    children: [...playgroundRoutes, { path: '*', Component: RouteError }],
  },
])

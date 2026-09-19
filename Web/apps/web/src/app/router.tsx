import { createBrowserRouter, type RouteObject } from 'react-router'
import { RequireAuth } from '@/features/auth'
import { LoginPage } from '@/pages/LoginPage'
import { ProjectsPage } from '@/pages/ProjectsPage'
import { RegisterPage } from '@/pages/RegisterPage'
import { SharePage } from '@/pages/SharePage'
import { RouteError } from './RouteError'
import { RouteLoading } from './RouteLoading'

// The playground runs the editor on a local document, with no account and no server; it only exists in development
// builds and is reached by its own path, never as the home page.
const playgroundRoute: RouteObject[] = import.meta.env.DEV
  ? [{ path: 'playground', lazy: async () => ({ Component: (await import('@/pages/PlaygroundPage')).PlaygroundPage }) }]
  : []

/** Exported so tests can mount the same routes in a memory router. */
export const routes: RouteObject[] = [
  {
    path: '/',
    ErrorBoundary: RouteError,
    // Shown while a lazy route (the editor) loads on the first navigation.
    HydrateFallback: RouteLoading,
    children: [
      {
        index: true,
        element: (
          <RequireAuth>
            <ProjectsPage />
          </RequireAuth>
        ),
      },
      {
        // The editor is the heavy part of the bundle: it is only fetched when a project is opened.
        path: 'p/:projectId',
        lazy: async () => {
          const { ProjectEditorPage } = await import('@/pages/ProjectEditorPage')
          return {
            Component: () => (
              <RequireAuth>
                <ProjectEditorPage />
              </RequireAuth>
            ),
          }
        },
      },
      {
        // An invitation is accepted for an account, so this page waits behind the guard: somebody who is not signed
        // in goes to the sign-in form and comes back here with the token still in the address.
        path: 'share/:token',
        element: (
          <RequireAuth>
            <SharePage />
          </RequireAuth>
        ),
      },
      { path: 'login', Component: LoginPage },
      { path: 'register', Component: RegisterPage },
      ...playgroundRoute,
      { path: '*', Component: RouteError },
    ],
  },
]

export const router = createBrowserRouter(routes)

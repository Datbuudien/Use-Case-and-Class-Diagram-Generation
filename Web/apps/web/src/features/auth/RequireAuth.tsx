import type { ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router'
import { RouteLoading } from '@/app/RouteLoading'
import { useSession } from './session'

/**
 * Guards a route. While the silent refresh is still running nothing is decided yet — showing the sign-in form during
 * that moment would throw out a visitor who is, in fact, signed in.
 */
export function RequireAuth({ children }: { children: ReactNode }) {
  const session = useSession()
  const location = useLocation()

  if (session.isPending) return <RouteLoading />
  if (!session.data) {
    const returnTo = `${location.pathname}${location.search}`
    return <Navigate to={`/login?returnTo=${encodeURIComponent(returnTo)}`} replace />
  }
  return children
}

import { lazy } from 'react'

export { QuotaBanner } from './QuotaBanner'

// The dashboards carry the charting library. Loaded lazily, they stay out of the editor, whose AI panel only needs the
// banner above: render them under a Suspense boundary.
export const UsageDashboard = lazy(() => import('./UsageDashboard').then((m) => ({ default: m.UsageDashboard })))
export const AdminDashboard = lazy(() => import('./AdminDashboard').then((m) => ({ default: m.AdminDashboard })))

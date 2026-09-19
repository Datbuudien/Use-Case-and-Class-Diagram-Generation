import { screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { messages } from '@/messages/vi'
import { resetAccessTokenForTests } from '@/shared/api/access-token'
import { fakeApi, json, problem } from '@/test/fake-api'
import { renderRoutes } from '@/test/render'
import { ProjectsPage } from './ProjectsPage'

const ME = { id: 'u1', email: 'me@uml.local', displayName: 'Nguyễn Đức Đạt', roles: ['USER'] }

const project = (id: string, name: string, role: string) => ({
  id,
  name,
  ownerId: role === 'owner' ? ME.id : 'u2',
  visibility: 'private',
  role,
  createdAt: '2026-09-18T08:00:00Z',
  updatedAt: '2026-09-18T09:00:00Z',
})

const signedIn = {
  'POST /api/auth/refresh': () => json({ accessToken: 'fresh', expiresIn: 900 }),
  'GET /api/auth/me': () => json(ME),
}

const routes = [
  { path: '/', element: <ProjectsPage /> },
  { path: '/p/:projectId', element: <p>editor</p> },
]

const openDashboard = () => renderRoutes(routes)

beforeEach(() => resetAccessTokenForTests())
afterEach(() => vi.unstubAllGlobals())

describe('the dashboard', () => {
  it('says what to do when there is nothing yet', async () => {
    fakeApi({ ...signedIn, 'GET /api/projects': () => json([]) })

    openDashboard()

    expect(await screen.findByText(messages.projects.empty)).toBeInTheDocument()
    expect(screen.getByText(messages.projects.emptyHint)).toBeInTheDocument()
    expect(screen.getByText(messages.projects.emptyShared)).toBeInTheDocument()
  })

  it('waits before it says the list is empty', () => {
    fakeApi({ ...signedIn, 'GET /api/projects': () => json([]) })

    openDashboard()

    expect(screen.getByText(messages.app.loading)).toBeInTheDocument()
    expect(screen.queryByText(messages.projects.empty)).not.toBeInTheDocument()
  })

  it('offers to try again when the list cannot be loaded', async () => {
    let attempts = 0
    const api = fakeApi({
      ...signedIn,
      'GET /api/projects': () => {
        attempts += 1
        return attempts === 1 ? problem(503, 'service-unavailable') : json([project('p1', 'Hệ thống bán vé', 'owner')])
      },
    })

    const { user } = openDashboard()
    expect(await screen.findByRole('alert')).toHaveTextContent(messages.errors['service-unavailable'])

    await user.click(screen.getByRole('button', { name: messages.projects.retry }))

    expect(await screen.findByText('Hệ thống bán vé')).toBeInTheDocument()
    expect(api.calledWith('GET /api/projects')).toBe(2)
  })

  /** A new project is empty and its owner wants to draw in it, so creating one goes straight to the editor. */
  it('creates a project and opens it', async () => {
    let sent: unknown = null
    const api = fakeApi({
      ...signedIn,
      'GET /api/projects': () => json([]),
      'POST /api/projects': ({ body }) => {
        sent = body
        return json(project('p9', 'Quản lý thư viện', 'owner'), 201)
      },
    })

    const { user, router } = openDashboard()
    await user.click(await screen.findByTestId('project-create'))
    await user.type(await screen.findByLabelText(messages.projects.name), 'Quản lý thư viện')
    await user.click(screen.getByTestId('create-project-submit'))

    expect(await screen.findByText('editor')).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/p/p9')
    expect(sent).toEqual({ name: 'Quản lý thư viện' })
    expect(api.calledWith('POST /api/projects')).toBe(1)
  })

  it('keeps the form open and explains a refused name', async () => {
    fakeApi({
      ...signedIn,
      'GET /api/projects': () => json([]),
      'POST /api/projects': () => problem(400, 'validation'),
    })

    const { user, router } = openDashboard()
    await user.click(await screen.findByTestId('project-create'))
    await user.type(await screen.findByLabelText(messages.projects.name), 'x')
    await user.click(screen.getByTestId('create-project-submit'))

    expect(await screen.findByRole('alert')).toHaveTextContent(messages.errors.validation)
    expect(router.state.location.pathname).toBe('/')
  })

  it('puts a shared project in the other section, with the actions of its role', async () => {
    fakeApi({
      ...signedIn,
      'GET /api/projects': () =>
        json([project('p1', 'Hệ thống bán vé', 'owner'), project('p2', 'Quản lý thư viện', 'viewer')]),
    })

    openDashboard()

    const shared = (await screen.findByRole('heading', { name: messages.projects.shared })).closest('section')
    expect(shared).toHaveTextContent('Quản lý thư viện')
    expect(shared).not.toHaveTextContent('Hệ thống bán vé')
    expect(screen.getAllByTestId('project-card')).toHaveLength(2)
    // Sharing belongs to the owned one only.
    expect(screen.getAllByTestId('project-share')).toHaveLength(1)
  })
})

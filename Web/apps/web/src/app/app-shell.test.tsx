import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { messages } from '@/messages'
import { resetAccessTokenForTests } from '@/shared/api/access-token'
import { fakeApi, json, problem } from '@/test/fake-api'
import { routes } from './router'

const OWNER = { id: 'u1', email: 'me@uml.local', displayName: 'Nguyễn Đức Đạt', roles: ['USER'] }

const project = (id: string, name: string, role: string) => ({
  id,
  name,
  ownerId: role === 'owner' ? OWNER.id : 'u2',
  visibility: 'private',
  role,
  createdAt: '2026-09-18T08:00:00Z',
  updatedAt: '2026-09-18T09:00:00Z',
})

const PROJECTS = [project('p1', 'Hệ thống bán vé', 'owner'), project('p2', 'Quản lý thư viện', 'viewer')]

const signedIn = {
  'POST /api/auth/refresh': () => json({ accessToken: 'fresh', expiresIn: 900 }),
  'GET /api/auth/me': () => json(OWNER),
  'GET /api/projects': () => json(PROJECTS),
}

const renderApp = (path: string) => {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return router
}

beforeEach(() => resetAccessTokenForTests())
afterEach(() => vi.unstubAllGlobals())

describe('the application shell', () => {
  it('sends a visitor who is not signed in to the sign-in page', async () => {
    fakeApi({ 'POST /api/auth/refresh': () => problem(401, 'invalid-refresh') })

    const router = renderApp('/')

    expect(await screen.findByRole('button', { name: 'Đăng nhập' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/login')
    expect(router.state.location.search).toBe('?returnTo=%2F')
  })

  /** The access token is gone after a reload; only the refresh cookie can say the visitor is still signed in. */
  it('keeps the session across a reload without asking for the password again', async () => {
    fakeApi(signedIn)

    renderApp('/')

    expect(await screen.findByText('Hệ thống bán vé')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Đăng nhập' })).not.toBeInTheDocument()
  })

  it('opens preferences from the collapsed sidebar and closes with Escape', async () => {
    fakeApi(signedIn)
    renderApp('/')
    await userEvent.click(await screen.findByRole('button', { name: messages.nav.collapse }))
    const account = await screen.findByRole('button', { name: new RegExp(OWNER.displayName) })
    await userEvent.click(account)
    await userEvent.click(screen.getByText(messages.nav.language))
    expect(await screen.findByRole('menuitemradio', { name: 'English' })).toBeInTheDocument()
    await userEvent.keyboard('{Escape}')
    expect(account).toHaveAttribute('aria-expanded', 'false')
    await userEvent.click(screen.getByRole('button', { name: messages.nav.expand }))
  })

  it('shows owned and shared projects apart', async () => {
    fakeApi(signedIn)

    renderApp('/')

    const owned = (await screen.findByRole('heading', { name: 'Của tôi' })).closest('section')
    const shared = screen.getByRole('heading', { name: 'Được chia sẻ với tôi' }).closest('section')

    expect(owned).toHaveTextContent('Hệ thống bán vé')
    expect(owned).not.toHaveTextContent('Quản lý thư viện')
    expect(shared).toHaveTextContent('Quản lý thư viện')
    expect(shared).toHaveTextContent('Chỉ xem')
  })

  it('signs in and lands on the project list', async () => {
    const api = fakeApi({
      'POST /api/auth/refresh': () => problem(401, 'invalid-refresh'),
      'POST /api/auth/login': ({ body }) =>
        (body as { email: string }).email === OWNER.email
          ? json({ accessToken: 'fresh', expiresIn: 900, user: OWNER })
          : problem(401, 'invalid-credentials'),
      'GET /api/projects': () => json(PROJECTS),
    })
    renderApp('/login')

    await userEvent.type(await screen.findByLabelText('Email'), OWNER.email)
    await userEvent.type(screen.getByLabelText('Mật khẩu'), 'correct horse battery')
    await userEvent.click(screen.getByRole('button', { name: 'Đăng nhập' }))

    expect(await screen.findByText('Hệ thống bán vé')).toBeInTheDocument()
    expect(api.calledWith('GET /api/auth/me')).toBe(0)
  })

  /**
   * Creating the account and starting a session are two calls: /auth/register makes the account but hands out no
   * token, so the app has to sign in afterwards or the new user would land back on the sign-in form.
   */
  it('signs a new account in straight after creating it', async () => {
    const api = fakeApi({
      'POST /api/auth/refresh': () => problem(401, 'invalid-refresh'),
      'POST /api/auth/register': ({ body }) =>
        json({ ...OWNER, ...(body as object), id: OWNER.id, roles: ['USER'] }, 201),
      'POST /api/auth/login': () => json({ accessToken: 'fresh', expiresIn: 900, user: OWNER }),
      'GET /api/projects': () => json(PROJECTS),
    })
    renderApp('/register')

    await userEvent.type(await screen.findByLabelText('Tên hiển thị'), 'Nguyễn Đức Đạt')
    await userEvent.type(screen.getByLabelText('Email'), OWNER.email)
    await userEvent.type(screen.getByLabelText('Mật khẩu'), 'correct horse battery')
    await userEvent.click(screen.getByRole('button', { name: 'Tạo tài khoản' }))

    expect(await screen.findByText('Hệ thống bán vé')).toBeInTheDocument()
    expect(api.calledWith('POST /api/auth/register')).toBe(1)
    expect(api.calledWith('POST /api/auth/login')).toBe(1)
  })

  it('explains a refused sign-in instead of showing the server text', async () => {
    fakeApi({
      'POST /api/auth/refresh': () => problem(401, 'invalid-refresh'),
      'POST /api/auth/login': () => problem(401, 'invalid-credentials'),
    })
    renderApp('/login')

    await userEvent.type(await screen.findByLabelText('Email'), 'me@uml.local')
    await userEvent.type(screen.getByLabelText('Mật khẩu'), 'wrong')
    await userEvent.click(screen.getByRole('button', { name: 'Đăng nhập' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Email hoặc mật khẩu không đúng.')
  })

  it('signs out and comes back to the sign-in page', async () => {
    // Signing out clears the refresh cookie and revokes the token on the server, so the next refresh has to fail —
    // otherwise the app would sign the visitor straight back in.
    let signedOut = false
    fakeApi({
      ...signedIn,
      'POST /api/auth/refresh': () =>
        signedOut ? problem(401, 'invalid-refresh') : json({ accessToken: 'fresh', expiresIn: 900 }),
      'POST /api/auth/logout': () => {
        signedOut = true
        return new Response(null, { status: 204 })
      },
    })
    const router = renderApp('/')
    await screen.findByText('Hệ thống bán vé')

    await userEvent.click(screen.getByRole('button', { name: /Tài khoản/ }))
    expect(screen.getByText(OWNER.email)).toBeInTheDocument()
    expect(screen.getByText(messages.nav.appearance)).toBeInTheDocument()
    expect(screen.getByText(messages.nav.language)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('menuitem', { name: 'Đăng xuất' }))

    expect(await screen.findByRole('button', { name: 'Đăng nhập' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/login')
  })

  it('offers to try again when the project list cannot be loaded', async () => {
    fakeApi({ ...signedIn, 'GET /api/projects': () => problem(503, 'service-unavailable') })

    renderApp('/')

    expect(await screen.findByRole('alert')).toHaveTextContent('Dịch vụ tạm thời không sẵn sàng')
    expect(screen.getByRole('button', { name: 'Thử lại' })).toBeInTheDocument()
  })

  /**
   * The editor waits for the document before it appears. The socket here never opens, which is what a slow or
   * unreachable collaboration server looks like: the visitor gets the waiting screen, never an empty canvas they
   * could draw on.
   */
  it('opens a project from the list and waits for the shared document', async () => {
    vi.stubGlobal(
      'WebSocket',
      class NeverOpens {
        static CONNECTING = 0
        readyState = 0
        binaryType = 'arraybuffer'
        close() {}
        send() {}
        addEventListener() {}
        removeEventListener() {}
      },
    )
    fakeApi({
      ...signedIn,
      'GET /api/projects/p1': () => json({ ...PROJECTS[0], members: [] }),
      'POST /api/projects/p1/collab-token': () => json({ token: 'collab-jwt', role: 'owner', expiresIn: 300 }),
    })
    const router = renderApp('/')

    await userEvent.click(await screen.findByRole('link', { name: /Hệ thống bán vé/ }))

    // The editor route is lazy: the location only moves once its module has loaded, which is the slowest import of
    // the app (React Flow, Yjs, the provider) and needs more than the default timeout.
    expect(await screen.findByText(messages.collab.opening, {}, { timeout: 10_000 })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/p/p1')
    expect(screen.queryByRole('toolbar')).not.toBeInTheDocument()
    // The wait above can take most of its 10 s on a busy run, so the test needs more than the default 5 s itself.
  }, 15_000)
})

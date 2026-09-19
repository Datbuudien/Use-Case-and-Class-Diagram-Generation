import { screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { messages } from '@/messages/vi'
import { fakeApi, json, problem } from '@/test/fake-api'
import { renderRoutes } from '@/test/render'
import { SharePage } from './SharePage'

const REDEEM = 'POST /api/share/tok-123/redeem'

const routes = [
  { path: '/share/:token', element: <SharePage /> },
  { path: '/p/:projectId', element: <p>editor</p> },
  { path: '/', element: <p>dashboard</p> },
]

const openLink = (options?: { strict: boolean }) => renderRoutes(routes, '/share/tok-123', options)

afterEach(() => vi.unstubAllGlobals())

describe('accepting a share link', () => {
  it('joins the project and opens it', async () => {
    const api = fakeApi({
      [REDEEM]: () => json({ projectId: 'p1', projectName: 'Hệ thống bán vé', role: 'editor' }),
    })

    const { router } = openLink()

    expect(await screen.findByText('editor')).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/p/p1')
    expect(api.calledWith(REDEEM)).toBe(1)
  })

  /** Every effect runs twice in development; a link that was accepted twice would write the membership twice. */
  it('sends the token once even when the page is mounted twice', async () => {
    const api = fakeApi({
      [REDEEM]: () => json({ projectId: 'p1', projectName: 'Hệ thống bán vé', role: 'viewer' }),
    })

    openLink({ strict: true })

    expect(await screen.findByText('editor')).toBeInTheDocument()
    expect(api.calledWith(REDEEM)).toBe(1)
  })

  /**
   * A wrong, expired and revoked link all answer 404, so the page cannot say which of the three it was — and says
   * so in one sentence rather than guessing.
   */
  it('explains a link that cannot be used and offers the way back', async () => {
    fakeApi({ [REDEEM]: () => problem(404, 'not-found') })

    const { router } = openLink()

    expect(await screen.findByRole('alert')).toHaveTextContent(messages.redeem.failed)
    expect(screen.getByRole('link', { name: messages.redeem.backToProjects })).toHaveAttribute('href', '/')
    expect(router.state.location.pathname).toBe('/share/tok-123')
  })
})

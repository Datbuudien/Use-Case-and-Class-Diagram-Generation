import { screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { messages } from '@/messages'
import { fakeApi, json, problem } from '@/test/fake-api'
import { renderWithProviders } from '@/test/render'
import { ShareDialog } from './ShareDialog'
import type { Project, ProjectRole } from './api'

const ME = 'aaaaaaaa-1111-4111-8111-111111111111'
const MATE = 'bbbbbbbb-2222-4222-8222-222222222222'

const project = (role: ProjectRole = 'owner'): Project => ({
  id: 'p1',
  name: 'Hệ thống bán vé',
  ownerId: ME,
  visibility: 'link',
  role,
  createdAt: '2026-09-18T08:00:00Z',
  updatedAt: '2026-09-18T09:00:00Z',
})

const detail = {
  ...project(),
  members: [
    { userId: ME, role: 'owner', joinedAt: '2026-09-18T08:00:00Z' },
    { userId: MATE, role: 'editor', joinedAt: '2026-09-18T10:00:00Z' },
  ],
}

const link = (over: Record<string, unknown> = {}) => ({
  id: 'l1',
  role: 'editor',
  expiresAt: '2026-09-25T08:00:00Z',
  revokedAt: null,
  active: true,
  createdAt: '2026-09-18T08:00:00Z',
  ...over,
})

const LINKS = 'GET /api/projects/p1/share-links'
const CREATE = 'POST /api/projects/p1/share-links'
const REVOKE = 'DELETE /api/projects/p1/share-links/l1'
const DETAIL = 'GET /api/projects/p1'
const ROLE_OF_MATE = `PATCH /api/projects/p1/members/${MATE}`
const REMOVE_MATE = `DELETE /api/projects/p1/members/${MATE}`

const loaded = {
  [LINKS]: () => json([link()]),
  [DETAIL]: () => json(detail),
}

const renderDialog = (role: ProjectRole = 'owner') =>
  renderWithProviders(<ShareDialog project={project(role)} currentUserId={ME} />)

const withClipboard = (writeText: () => Promise<void>) => {
  Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
}

afterEach(() => {
  vi.unstubAllGlobals()
  Reflect.deleteProperty(navigator, 'clipboard')
})

describe('the share dialog', () => {
  it('is not offered to anybody but an owner', () => {
    fakeApi({})

    renderDialog('editor')

    expect(screen.queryByTestId('project-share')).not.toBeInTheDocument()
  })

  it('asks for nothing until it is opened', async () => {
    const api = fakeApi(loaded)

    const { user } = renderDialog()
    expect(api.calledWith(LINKS)).toBe(0)
    expect(api.calledWith(DETAIL)).toBe(0)

    await user.click(screen.getByTestId('project-share'))

    expect(await screen.findByTestId('share-link-list')).toBeInTheDocument()
    expect(api.calledWith(DETAIL)).toBe(1)
  })

  it('creates a link with the chosen role and lifetime, and shows its address once', async () => {
    let sent: unknown = null
    const api = fakeApi({
      ...loaded,
      [CREATE]: ({ body }) => {
        sent = body
        return json({ id: 'l2', token: 'tok-123', role: 'viewer', expiresAt: '2026-09-19T08:00:00Z' }, 201)
      },
    })

    const { user } = renderDialog()
    await user.click(screen.getByTestId('project-share'))
    await user.selectOptions(await screen.findByLabelText(messages.share.role), 'viewer')
    await user.selectOptions(screen.getByLabelText(messages.share.expiresIn), '1')
    await user.click(screen.getByTestId('share-create'))

    const box = await screen.findByTestId('share-new-link')
    expect(sent).toEqual({ role: 'viewer', expiresInDays: 1 })
    expect(api.calledWith(CREATE)).toBe(1)
    expect(within(box).getByLabelText(messages.share.newLinkLabel)).toHaveValue(
      `${window.location.origin}/share/tok-123`,
    )
    // The raw token is never stored, so the warning that it will not come back has to be on screen with it.
    expect(within(box).getByText(messages.share.newLinkHint)).toBeInTheDocument()
  })

  it('says so when the clipboard refuses instead of claiming the link was copied', async () => {
    fakeApi({
      ...loaded,
      [CREATE]: () => json({ id: 'l2', token: 'tok-123', role: 'editor', expiresAt: '2026-09-25T08:00:00Z' }, 201),
    })

    const { user } = renderDialog()
    withClipboard(() => Promise.reject(new Error('not allowed')))
    await user.click(screen.getByTestId('project-share'))
    await user.click(await screen.findByTestId('share-create'))
    await user.click(await screen.findByTestId('share-copy'))

    expect(await screen.findByText(messages.share.copyFailed)).toBeInTheDocument()
  })

  it('copies the address of a fresh link', async () => {
    const writeText = vi.fn(() => Promise.resolve())
    fakeApi({
      ...loaded,
      [CREATE]: () => json({ id: 'l2', token: 'tok-123', role: 'editor', expiresAt: '2026-09-25T08:00:00Z' }, 201),
    })

    const { user } = renderDialog()
    withClipboard(writeText)
    await user.click(screen.getByTestId('project-share'))
    await user.click(await screen.findByTestId('share-create'))
    await user.click(await screen.findByTestId('share-copy'))

    expect(writeText).toHaveBeenCalledWith(`${window.location.origin}/share/tok-123`)
  })

  it('revokes a link and stops offering to revoke it again', async () => {
    let revoked = false
    const api = fakeApi({
      ...loaded,
      [LINKS]: () => json([revoked ? link({ active: false, revokedAt: '2026-09-19T08:00:00Z' }) : link()]),
      [REVOKE]: () => {
        revoked = true
        return new Response(null, { status: 204 })
      },
    })

    const { user } = renderDialog()
    await user.click(screen.getByTestId('project-share'))
    await user.click(await screen.findByTestId('share-revoke'))

    // The row itself has to say so: the toast that confirms it disappears on its own.
    await waitFor(() => expect(screen.queryByTestId('share-revoke')).not.toBeInTheDocument())
    expect(within(screen.getByTestId('share-link-row')).getByText(messages.share.linkRevoked)).toBeInTheDocument()
    expect(api.calledWith(REVOKE)).toBe(1)
  })

  it('tells an expired link from a revoked one', async () => {
    fakeApi({ ...loaded, [LINKS]: () => json([link({ active: false })]) })

    const { user } = renderDialog()
    await user.click(screen.getByTestId('project-share'))

    const row = await screen.findByTestId('share-link-row')
    expect(within(row).getByText(messages.share.linkExpired)).toBeInTheDocument()
    expect(within(row).queryByTestId('share-revoke')).not.toBeInTheDocument()
  })

  it('changes the role of another member', async () => {
    let sent: unknown = null
    const api = fakeApi({
      ...loaded,
      [ROLE_OF_MATE]: ({ body }) => {
        sent = body
        return json({ userId: MATE, role: 'viewer', joinedAt: '2026-09-18T10:00:00Z' })
      },
    })

    const { user } = renderDialog()
    await user.click(screen.getByTestId('project-share'))
    const rows = await screen.findAllByTestId('member-row')
    await user.selectOptions(within(rows[1]!).getByTestId('member-role'), 'viewer')

    expect(api.calledWith(ROLE_OF_MATE)).toBe(1)
    expect(sent).toEqual({ role: 'viewer' })
  })

  it('removes a member only after the question has been answered', async () => {
    const api = fakeApi({ ...loaded, [REMOVE_MATE]: () => new Response(null, { status: 204 }) })

    const { user } = renderDialog()
    await user.click(screen.getByTestId('project-share'))
    const rows = await screen.findAllByTestId('member-row')

    await user.click(within(rows[1]!).getByTestId('member-remove'))
    expect(api.calledWith(REMOVE_MATE)).toBe(0)

    await user.click(within(rows[1]!).getByTestId('member-remove-confirm'))
    expect(api.calledWith(REMOVE_MATE)).toBe(1)
  })

  /** Demoting or removing yourself from here would take the dialog away in the middle of an action. */
  it('shows the signed-in owner as a member without controls', async () => {
    fakeApi(loaded)

    const { user } = renderDialog()
    await user.click(screen.getByTestId('project-share'))
    const rows = await screen.findAllByTestId('member-row')

    // Yourself by name only; the account id is for telling the other members apart.
    expect(within(rows[0]!).getByText(messages.share.you, { selector: 'p' })).toBeInTheDocument()
    expect(within(rows[0]!).queryByText(/^[0-9a-f]{8}$/)).not.toBeInTheDocument()
    expect(within(rows[0]!).queryByTestId('member-role')).not.toBeInTheDocument()
    expect(within(rows[0]!).queryByTestId('member-remove')).not.toBeInTheDocument()
    const select = within(rows[1]!).getByTestId('member-role')
    expect(within(select).getAllByRole('option').map((option) => option.getAttribute('value'))).toEqual([
      'editor',
      'viewer',
    ])
  })

  it('reports each list that cannot be loaded on its own', async () => {
    fakeApi({ [LINKS]: () => problem(503, 'service-unavailable'), [DETAIL]: () => problem(503, 'service-unavailable') })

    const { user } = renderDialog()
    await user.click(screen.getByTestId('project-share'))

    expect(await screen.findByText(messages.share.linksLoadFailed)).toBeInTheDocument()
    expect(await screen.findByText(messages.share.membersLoadFailed)).toBeInTheDocument()
    expect(screen.queryByTestId('share-link-row')).not.toBeInTheDocument()
  })

  it('says when a project has no links yet', async () => {
    fakeApi({ ...loaded, [LINKS]: () => json([]) })

    const { user } = renderDialog()
    await user.click(screen.getByTestId('project-share'))

    expect(await screen.findByText(messages.share.linksEmpty)).toBeInTheDocument()
  })
})

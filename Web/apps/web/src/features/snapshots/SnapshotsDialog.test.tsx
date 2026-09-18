import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { createUndoManager, initDoc } from '@uml/diagram-core'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import * as Y from 'yjs'
import { CollabContext, type CollabRole, type CollabState } from '@/features/collab'
import { messages } from '@/messages/vi'
import { fakeApi, json, problem } from '@/test/fake-api'
import { SnapshotsDialog } from './SnapshotsDialog'

const PROJECT_ID = 'p-1'
const ME = { id: 'u1', email: 'me@uml.local', displayName: 'Nguyễn Đức Đạt', roles: ['USER'] }

const snapshot = (id: string, reason: string, createdAt: string, createdBy: string | null = ME.id) => ({
  id,
  reason,
  createdBy,
  createdAt,
  jobId: null,
  diagrams: [
    { id: 'd1', type: 'usecase', name: 'Mượn sách' },
    { id: 'd2', type: 'class', name: 'Thư viện' },
  ],
})

const SNAPSHOTS = [
  snapshot('s2', 'before_ai', '2026-09-19T03:20:00Z', null),
  snapshot('s1', 'manual', '2026-09-19T02:00:00Z'),
]

const session = {
  'POST /api/auth/refresh': () => json({ accessToken: 'fresh', expiresIn: 900 }),
  'GET /api/auth/me': () => json(ME),
}

const list = `GET /api/projects/${PROJECT_ID}/snapshots`
const create = `POST /api/projects/${PROJECT_ID}/snapshots`
const restore = `POST /api/projects/${PROJECT_ID}/snapshots/s1/restore`

function renderDialog(role: CollabRole = 'editor') {
  const doc = new Y.Doc({ guid: PROJECT_ID })
  initDoc(doc, 'init')
  const state: CollabState = {
    doc,
    provider: null,
    role,
    status: 'connected',
    synced: true,
    unsynced: 0,
    authError: null,
    undo: createUndoManager(doc),
  }
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={queryClient}>
      <CollabContext.Provider value={state}>
        <SnapshotsDialog projectId={PROJECT_ID} />
      </CollabContext.Provider>
    </QueryClientProvider>,
  )
  return userEvent.setup()
}

const openDialog = async (user: ReturnType<typeof userEvent.setup>) => user.click(screen.getByTestId('snapshots-open'))

afterEach(() => vi.unstubAllGlobals())

describe('the snapshot dialog', () => {
  it('asks for nothing until it is opened, then lists the snapshots newest first', async () => {
    const api = fakeApi({ ...session, [list]: () => json(SNAPSHOTS) })

    const user = renderDialog()
    expect(api.calledWith(list)).toBe(0)

    await openDialog(user)

    const rows = await screen.findAllByTestId('snapshot-row')
    expect(rows).toHaveLength(2)
    expect(within(rows[0]!).getByText(/Trước khi AI sửa/)).toBeInTheDocument()
    expect(within(rows[0]!).getByText('Mượn sách · Thư viện')).toBeInTheDocument()
    // Only the one this account took is marked; nobody else's name is known here.
    expect(within(rows[1]!).getByText(new RegExp(messages.snapshots.byYou))).toBeInTheDocument()
    expect(within(rows[0]!).queryByText(new RegExp(messages.snapshots.byYou))).not.toBeInTheDocument()
  })

  it('takes a snapshot and shows the list again with it in', async () => {
    let taken = false
    const api = fakeApi({
      ...session,
      [list]: () => json(taken ? [snapshot('s3', 'manual', '2026-09-19T04:00:00Z'), ...SNAPSHOTS] : SNAPSHOTS),
      [create]: () => {
        taken = true
        return json(snapshot('s3', 'manual', '2026-09-19T04:00:00Z'), 201)
      },
    })

    const user = renderDialog()
    await openDialog(user)
    await screen.findAllByTestId('snapshot-row')
    await user.click(screen.getByTestId('snapshot-create'))

    expect(await screen.findAllByTestId('snapshot-row')).toHaveLength(3)
    expect(api.calledWith(create)).toBe(1)
  })

  it('restores only after the question has been answered', async () => {
    const api = fakeApi({
      ...session,
      [list]: () => json(SNAPSHOTS),
      [restore]: () => json({ snapshotId: 's4', restoredFrom: 's1', diagrams: [] }),
    })

    const user = renderDialog()
    await openDialog(user)
    const rows = await screen.findAllByTestId('snapshot-row')

    await user.click(within(rows[1]!).getByTestId('snapshot-restore'))
    expect(api.calledWith(restore)).toBe(0)
    expect(within(rows[1]!).getByText(/Khôi phục về bản lưu lúc/)).toBeInTheDocument()

    await user.click(within(rows[1]!).getByRole('button', { name: messages.snapshots.cancel }))
    expect(api.calledWith(restore)).toBe(0)

    await user.click(within(rows[1]!).getByTestId('snapshot-restore'))
    await user.click(within(rows[1]!).getByTestId('snapshot-confirm'))

    expect(api.calledWith(restore)).toBe(1)
  })

  it('lets a viewer read the list but not write one or restore from it', async () => {
    const api = fakeApi({ ...session, [list]: () => json(SNAPSHOTS) })

    const user = renderDialog('viewer')
    await openDialog(user)

    expect(await screen.findAllByTestId('snapshot-row')).toHaveLength(2)
    expect(screen.getByText(messages.snapshots.viewerHint)).toBeInTheDocument()
    expect(screen.getByTestId('snapshot-create')).toBeDisabled()
    for (const button of screen.getAllByTestId('snapshot-restore')) expect(button).toBeDisabled()
    expect(api.calledWith(create)).toBe(0)
  })

  it('says so when the list cannot be loaded', async () => {
    fakeApi({ ...session, [list]: () => problem(503, 'service-unavailable') })

    const user = renderDialog()
    await openDialog(user)

    expect(await screen.findByRole('alert')).toHaveTextContent(messages.snapshots.loadFailed)
    expect(screen.queryByTestId('snapshot-row')).not.toBeInTheDocument()
  })
})

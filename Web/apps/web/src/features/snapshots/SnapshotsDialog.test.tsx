import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { createUndoManager, initDoc } from '@uml/diagram-core'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import * as Y from 'yjs'
import { CollabContext, type CollabRole, type CollabState } from '@/features/collab'
import { messages } from '@/messages'
import { fakeApi, json, problem } from '@/test/fake-api'
import { SnapshotsDialog } from './SnapshotsDialog'

const PROJECT_ID = 'p-1'
const ME = { id: 'u1', email: 'me@uml.local', displayName: 'Nguyễn Đức Đạt', roles: ['USER'] }

type Reason = 'manual' | 'before_ai' | 'before_restore'

const snapshot = (
  id: string,
  reason: Reason,
  minute: number,
  {
    label = id as string | null,
    parentId = null as string | null,
    head = false,
    createdBy = ME.id as string | null,
  } = {},
) => ({
  id,
  reason,
  label,
  note: null,
  parentId,
  head,
  createdBy,
  createdAt: `2026-11-03T03:${String(minute).padStart(2, '0')}:00Z`,
  updatedAt: `2026-11-03T03:${String(minute).padStart(2, '0')}:00Z`,
  jobId: null,
  diagrams: [
    { id: 'd1', type: 'usecase', name: 'Mượn sách' },
    { id: 'd2', type: 'class', name: 'Thư viện' },
  ],
})

// A → B, then A restored and C taken: C and B are siblings under A. An automatic snapshot hangs under C.
const TREE = [
  snapshot('ai', 'before_ai', 40, { label: null, parentId: 'C', head: true, createdBy: null }),
  snapshot('C', 'manual', 30, { parentId: 'A' }),
  snapshot('B', 'manual', 20, { parentId: 'A', createdBy: 'aaaabbbb-0000-0000-0000-000000000000' }),
  snapshot('A', 'manual', 10),
]

const detailOf = (id: string) => ({
  ...TREE.find((found) => found.id === id)!,
  ir: {
    diagrams: [
      {
        id: 'd2',
        type: 'class',
        name: 'Thư viện',
        ir: { schemaVersion: '1.2', classes: [{ name: 'Book' }, { name: 'Member' }], relations: [{}], constraints: [] },
      },
    ],
  },
})

const session = {
  'POST /api/auth/refresh': () => json({ accessToken: 'fresh', expiresIn: 900 }),
  'GET /api/auth/me': () => json(ME),
}

const base = `/api/projects/${PROJECT_ID}/snapshots`
const list = `GET ${base}`
const create = `POST ${base}`
const detail = (id: string) => `GET ${base}/${id}`
const restore = (id: string) => `POST ${base}/${id}/restore`
const overwrite = (id: string) => `POST ${base}/${id}/overwrite`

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

type User = ReturnType<typeof userEvent.setup>

const openDialog = async (user: User) => {
  await user.click(screen.getByTestId('snapshots-open'))
  return screen.findAllByTestId('snapshot-node')
}

const node = (id: string) =>
  screen.getAllByTestId('snapshot-node').find((element) => element.dataset.snapshotId === id)!

afterEach(() => vi.unstubAllGlobals())

describe('the snapshot tree', () => {
  it('asks for nothing until it is opened, then draws the snapshots newest first with their branches', async () => {
    const api = fakeApi({
      ...session,
      [list]: () => json(TREE),
      [`GET /api/projects/${PROJECT_ID}`]: () =>
        json({
          id: PROJECT_ID,
          name: 'Thư viện',
          ownerId: 'aaaabbbb-0000-0000-0000-000000000000',
          visibility: 'private',
          role: 'editor',
          createdAt: '2026-10-01T00:00:00Z',
          updatedAt: '2026-10-01T00:00:00Z',
          members: [
            {
              userId: 'aaaabbbb-0000-0000-0000-000000000000',
              email: 'lan@uml.test',
              role: 'owner',
              joinedAt: '2026-10-01T00:00:00Z',
            },
          ],
        }),
    })

    const user = renderDialog()
    expect(api.calledWith(list)).toBe(0)
    const nodes = await openDialog(user)

    // The snapshot taken before the AI run is not listed: only what people saved.
    expect(nodes.map((element) => element.dataset.snapshotId)).toEqual(['C', 'B', 'A'])
    // C and B both hang under A, in two columns.
    expect(node('C').dataset.parentId).toBe('A')
    expect(node('B').dataset.parentId).toBe('A')
    expect(node('C').dataset.lane).not.toBe(node('B').dataset.lane)
    expect(screen.queryByText(/^Trước khi AI chỉnh sửa /)).not.toBeInTheDocument()
    // The document stands after the hidden AI snapshot, so the mark goes to the saved snapshot it hangs under.
    expect(node('C')).toHaveAttribute('aria-current', 'step')
    expect(within(node('C')).getByText(messages.snapshots.current)).toBeInTheDocument()
    expect(within(node('B')).queryByText(messages.snapshots.current)).not.toBeInTheDocument()
    // Authors: this account, and another member by their email — never by an account id.
    expect(within(node('A')).getByText(/· bạn$/)).toBeInTheDocument()
    expect(await within(node('B')).findByText(/· lan@uml\.test$/)).toBeInTheDocument()
    expect(node('B')).not.toHaveTextContent('aaaabbbb')
    expect(api.calledWith(detail('A'))).toBe(0)
  })

  it('previews a snapshot when its node is picked', async () => {
    const api = fakeApi({ ...session, [list]: () => json(TREE), [detail('C')]: () => json(detailOf('C')) })

    const user = renderDialog()
    await openDialog(user)
    expect(screen.getByText(messages.snapshots.pickHint)).toBeInTheDocument()
    await user.click(node('C'))

    const preview = screen.getByTestId('snapshot-preview')
    expect(within(preview).getByTestId('snapshot-preview-name')).toHaveTextContent('C')
    expect(await within(preview).findByText(/2 lớp · 1 quan hệ/)).toBeInTheDocument()
    expect(within(preview).getByText('Book, Member')).toBeInTheDocument()
    expect(api.calledWith(detail('C'))).toBe(1)
    expect(node('C')).toHaveAttribute('aria-pressed', 'true')
  })

  it('says so when the list cannot be loaded', async () => {
    fakeApi({ ...session, [list]: () => problem(503, 'service-unavailable') })

    const user = renderDialog()
    await user.click(screen.getByTestId('snapshots-open'))

    expect(await screen.findByRole('alert')).toHaveTextContent(messages.snapshots.loadFailed)
    expect(screen.queryByTestId('snapshot-node')).not.toBeInTheDocument()
  })
})

describe('restoring', () => {
  const restoreRoutes = (bodies: unknown[]) => ({
    ...session,
    [list]: () => json(TREE),
    [detail('A')]: () => json(detailOf('A')),
    [restore('A')]: ({ body }: { body: unknown }) => {
      bodies.push(body)
      return json({ savedSnapshotId: null, restoredFrom: 'A', diagrams: [] })
    },
  })

  const askToRestoreA = async (user: User) => {
    await openDialog(user)
    await user.click(node('A'))
    await user.click(screen.getByTestId('snapshot-restore'))
    return screen.getByTestId('restore-choice')
  }

  it('asks whether to save first, warns that not saving cannot be undone, and does nothing on cancel', async () => {
    const bodies: unknown[] = []
    const api = fakeApi(restoreRoutes(bodies))
    const user = renderDialog()

    const choice = await askToRestoreA(user)

    expect(within(choice).getByText(messages.snapshots.restoreQuestion)).toBeInTheDocument()
    expect(within(choice).getByTestId('restore-discard-warning')).toHaveTextContent(
      messages.snapshots.restoreDiscardWarning,
    )
    // Saving is the default answer: the name has the focus and is filled in.
    expect(within(choice).getByTestId('restore-save-name')).toHaveFocus()
    expect((within(choice).getByTestId('restore-save-name') as HTMLInputElement).value).toMatch(/^Trước khi khôi phục /)

    await user.click(within(choice).getByTestId('restore-choice-cancel'))

    expect(api.calledWith(restore('A'))).toBe(0)
    expect(screen.getByTestId('snapshot-tree')).toBeInTheDocument()
  })

  it('saves the current state under the given name, then restores, when Enter is pressed', async () => {
    const bodies: unknown[] = []
    fakeApi(restoreRoutes(bodies))
    const user = renderDialog()

    const choice = await askToRestoreA(user)
    const name = within(choice).getByTestId('restore-save-name')
    await user.clear(name)
    await user.type(name, 'Bản đang làm{Enter}')

    await waitFor(() => expect(bodies).toEqual([{ save: { label: 'Bản đang làm', note: null } }]))
  })

  it('restores without saving when told not to save', async () => {
    const bodies: unknown[] = []
    fakeApi(restoreRoutes(bodies))
    const user = renderDialog()

    const choice = await askToRestoreA(user)
    await user.click(within(choice).getByTestId('restore-choice-discard'))

    await waitFor(() => expect(bodies).toEqual([{ save: null }]))
  })

  it('does not save under an empty name', async () => {
    const bodies: unknown[] = []
    const api = fakeApi(restoreRoutes(bodies))
    const user = renderDialog()

    const choice = await askToRestoreA(user)
    await user.clear(within(choice).getByTestId('restore-save-name'))
    await user.click(within(choice).getByTestId('restore-choice-save'))

    expect(within(choice).getByText(messages.snapshots.nameRequired)).toBeInTheDocument()
    expect(api.calledWith(restore('A'))).toBe(0)
  })
})

describe('saving', () => {
  it('creates a new snapshot with a name and a note', async () => {
    const bodies: unknown[] = []
    fakeApi({
      ...session,
      [list]: () => json(TREE),
      [create]: ({ body }) => {
        bodies.push(body)
        return json(snapshot('D', 'manual', 50, { parentId: 'ai', head: true }), 201)
      },
    })
    const user = renderDialog()
    await openDialog(user)

    await user.click(screen.getByTestId('snapshot-create'))
    expect(screen.getByTestId('snapshot-mode-new')).toBeChecked()
    await user.clear(screen.getByTestId('snapshot-name'))
    await user.click(screen.getByTestId('snapshot-save-submit'))
    expect(screen.getByText(messages.snapshots.nameRequired)).toBeInTheDocument()

    await user.type(screen.getByTestId('snapshot-name'), 'Bản D')
    await user.type(screen.getByTestId('snapshot-note'), 'Sau buổi họp')
    await user.click(screen.getByTestId('snapshot-save-submit'))

    await waitFor(() => expect(bodies).toEqual([{ label: 'Bản D', note: 'Sau buổi họp' }]))
  })

  it('overwrites only the newest manual snapshot, and only after a second confirmation', async () => {
    const bodies: unknown[] = []
    const api = fakeApi({
      ...session,
      [list]: () => json(TREE),
      [overwrite('C')]: ({ body }) => {
        bodies.push(body)
        return json(snapshot('C', 'manual', 30, { parentId: 'A', head: true }))
      },
    })
    const user = renderDialog()
    await openDialog(user)

    await user.click(screen.getByTestId('snapshot-create'))
    // The newest snapshot is an automatic one; the newest manual one is C, and that is what is offered.
    expect(screen.getByText(messages.snapshots.overwriteTarget('C'))).toBeInTheDocument()
    await user.click(screen.getByTestId('snapshot-mode-overwrite'))
    expect(screen.getByTestId('snapshot-name')).toHaveValue('C')
    await user.click(screen.getByTestId('snapshot-save-submit'))

    expect(screen.getByRole('alert')).toHaveTextContent(messages.snapshots.overwriteConfirm('C'))
    expect(api.calledWith(overwrite('C'))).toBe(0)
    await user.click(screen.getByTestId('snapshot-overwrite-confirm'))

    await waitFor(() => expect(bodies).toEqual([{ label: 'C', note: null }]))
    expect(api.calledWith(create)).toBe(0)
  })

  it('offers no overwrite when there is no manual snapshot', async () => {
    fakeApi({
      ...session,
      [list]: () =>
        json([
          snapshot('ai', 'before_ai', 40, { label: null, head: true, createdBy: null, parentId: 'kept' }),
          snapshot('kept', 'before_restore', 30),
        ]),
    })
    const user = renderDialog()
    await openDialog(user)

    await user.click(screen.getByTestId('snapshot-create'))

    expect(screen.getByTestId('snapshot-mode-overwrite')).toBeDisabled()
    expect(screen.getByText(messages.snapshots.overwriteNone)).toBeInTheDocument()
  })
})

describe('a viewer', () => {
  it('sees the tree and the preview but cannot save, rename or restore', async () => {
    const api = fakeApi({ ...session, [list]: () => json(TREE), [detail('B')]: () => json(detailOf('B')) })

    const user = renderDialog('viewer')
    await openDialog(user)
    await user.click(node('B'))

    expect(screen.getByText(messages.snapshots.viewerHint)).toBeInTheDocument()
    expect(screen.getByTestId('snapshot-create')).toBeDisabled()
    expect(screen.getByTestId('snapshot-restore')).toBeDisabled()
    expect(screen.getByTestId('snapshot-rename')).toBeDisabled()
    expect(await screen.findByText(/2 lớp/)).toBeInTheDocument()
    expect(api.seen.filter((call) => call.startsWith('POST /api/projects'))).toEqual([])
  })
})

import { createUndoManager, listDiagrams, readDiagramSnapshot } from '@uml/diagram-core'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Toaster } from 'sonner'
import { describe, expect, it, vi } from 'vitest'
import * as Y from 'yjs'
import { CollabContext, type CollabRole, type CollabState } from '@/features/collab'
import { ensureDefaultDiagrams } from '@/features/diagram'
import { messages } from '@/messages/vi'
import { sampleFile } from '@/test/diagram-fixtures'
import { ImportButton } from './ImportButton'

function renderButton(role: CollabRole = 'editor') {
  const doc = new Y.Doc()
  ensureDefaultDiagrams(doc)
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
  const onImported = vi.fn()
  render(
    <CollabContext.Provider value={state}>
      <ImportButton onImported={onImported} />
      <Toaster />
    </CollabContext.Provider>,
  )
  return { doc, onImported, user: userEvent.setup() }
}

const fileOf = (content: unknown, name = 'sample_007.json') =>
  new File([JSON.stringify(content)], name, { type: 'application/json' })

const classCount = (doc: Y.Doc) =>
  readDiagramSnapshot(doc, listDiagrams(doc).find((diagram) => diagram.type === 'class')?.id as string).nodes.length

describe('ImportButton', () => {
  it('imports a valid file straight away', async () => {
    const { doc, onImported, user } = renderButton()

    await user.upload(screen.getByTestId('import-input'), fileOf(sampleFile))

    await waitFor(() => expect(onImported).toHaveBeenCalledTimes(1))
    expect(classCount(doc)).toBe(3)
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(await screen.findByText(/sample_007\.json/)).toBeInTheDocument()
  })

  it('asks before importing a file lint has something to say about', async () => {
    const { doc, onImported, user } = renderButton()
    const draft = structuredClone(sampleFile)
    draft.class.classes[1]!.attributes[0]!.name = 'Status'

    await user.upload(screen.getByTestId('import-input'), fileOf(draft))

    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByText(messages.import.warningTitle)).toBeInTheDocument()
    expect(within(dialog).getByTestId('import-problems')).toHaveTextContent('naming')
    // Nothing is written while the question is open.
    expect(classCount(doc)).toBe(0)
    expect(onImported).not.toHaveBeenCalled()

    await user.click(within(dialog).getByTestId('import-confirm'))
    await waitFor(() => expect(classCount(doc)).toBe(3))
    expect(onImported).toHaveBeenCalledTimes(1)
  })

  it('leaves the document alone when the question is dismissed', async () => {
    const { doc, onImported, user } = renderButton()
    const draft = structuredClone(sampleFile)
    draft.class.classes[1]!.attributes[0]!.name = 'Status'

    await user.upload(screen.getByTestId('import-input'), fileOf(draft))
    const dialog = await screen.findByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: messages.import.cancel }))

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(classCount(doc)).toBe(0)
    expect(onImported).not.toHaveBeenCalled()
  })

  it('lists the problems of a file it refuses, and offers no way to import it', async () => {
    const { doc, onImported, user } = renderButton()
    const broken = structuredClone(sampleFile)
    broken.class.relations[0]!.to = 'c404'

    await user.upload(screen.getByTestId('import-input'), fileOf(broken, 'broken.json'))

    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByText(messages.import.blockedTitle)).toBeInTheDocument()
    expect(within(dialog).getByText(/broken\.json/)).toBeInTheDocument()
    expect(within(dialog).getByTestId('import-problems')).toHaveTextContent('missing-endpoint')
    expect(within(dialog).queryByTestId('import-confirm')).not.toBeInTheDocument()
    expect(classCount(doc)).toBe(0)
    expect(onImported).not.toHaveBeenCalled()
  })

  it('says so when the file is not JSON at all', async () => {
    const { user } = renderButton()
    await user.upload(screen.getByTestId('import-input'), new File(['{ not json'], 'notes.json'))

    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByText(messages.import.invalidJson, { exact: false })).toBeInTheDocument()
  })

  it('refuses a file far too large to be a diagram, without reading it', async () => {
    const { doc, user } = renderButton()
    const huge = new File(['x'.repeat(6 * 1024 * 1024)], 'dump.json', { type: 'application/json' })

    await user.upload(screen.getByTestId('import-input'), huge)

    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByText(messages.import.tooLarge, { exact: false })).toBeInTheDocument()
    expect(classCount(doc)).toBe(0)
  })

  it('is closed to a viewer', () => {
    renderButton('viewer')
    expect(screen.getByTestId('import-open')).toBeDisabled()
  })
})

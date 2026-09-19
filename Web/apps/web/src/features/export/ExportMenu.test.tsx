import { createUndoManager, listDiagrams } from '@uml/diagram-core'
import { ReactFlowProvider } from '@xyflow/react'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Toaster } from 'sonner'
import { afterEach, describe, expect, it, vi } from 'vitest'
import * as Y from 'yjs'
import { CollabContext, type CollabState } from '@/features/collab'
import { ensureDefaultDiagrams } from '@/features/diagram'
import { messages } from '@/messages/vi'
import { sampleFile } from '@/test/diagram-fixtures'
import { ExportMenu } from './ExportMenu'
import { applyImport, planImport } from './import-file'

const { downloadBlob, downloadUrl } = vi.hoisted(() => ({ downloadBlob: vi.fn(), downloadUrl: vi.fn() }))
vi.mock('@/shared/lib/download', () => ({ downloadBlob, downloadUrl }))

async function renderMenu(projectName?: string) {
  const doc = new Y.Doc()
  ensureDefaultDiagrams(doc)
  applyImport(doc, await planImport(JSON.stringify(sampleFile)))
  const state: CollabState = {
    doc,
    provider: null,
    role: 'editor',
    status: 'connected',
    synced: true,
    unsynced: 0,
    authError: null,
    undo: createUndoManager(doc),
  }
  render(
    <CollabContext.Provider value={state}>
      <ReactFlowProvider>
        <ExportMenu diagram={listDiagrams(doc)[0]} projectName={projectName} />
      </ReactFlowProvider>
      <Toaster />
    </CollabContext.Provider>,
  )
  return { doc, user: userEvent.setup() }
}

const savedText = async () => {
  const [blob] = downloadBlob.mock.calls[0] as unknown as [Blob, string]
  return JSON.parse(await blob.text()) as Record<string, unknown>
}

afterEach(() => vi.clearAllMocks())

describe('ExportMenu', () => {
  it('saves every diagram of the project in one file', async () => {
    const { user } = await renderMenu('Quản lý thư viện')

    await user.click(screen.getByTestId('export-menu'))
    await user.click(await screen.findByTestId('export-project'))

    expect(downloadBlob).toHaveBeenCalledTimes(1)
    expect(downloadBlob.mock.calls[0]?.[1]).toBe('quan-ly-thu-vien.json')
    const file = await savedText()
    expect(file).toMatchObject({ format: 'uml-collab-project', name: 'Quản lý thư viện' })
    expect(file.diagrams).toHaveLength(2)
    expect(await screen.findByText(messages.export.projectDone('quan-ly-thu-vien.json', 2))).toBeInTheDocument()
  })

  it('saves the IR of the open diagram on its own', async () => {
    const { user } = await renderMenu()

    await user.click(screen.getByTestId('export-menu'))
    await user.click(await screen.findByTestId('export-json'))

    expect(downloadBlob.mock.calls[0]?.[1]).toBe('use-case.json')
    expect(await savedText()).toMatchObject({ schemaVersion: '1.2', system: { name: 'Library' } })
  })
})

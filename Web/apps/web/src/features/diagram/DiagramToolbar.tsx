import type { DiagramInfo } from '@uml/diagram-core'
import { Keyboard, Languages, LayoutGrid, PanelRight, Redo2, Undo2 } from 'lucide-react'
import type { ReactNode } from 'react'
import { useCollab, useUndoState } from '@/features/collab'
import { ImportButton, type ImportResult } from '@/features/export'
import { SnapshotsDialog } from '@/features/snapshots'
import { messages } from '@/messages'
import { locale, setLocale } from '@/shared/lib/locale'
import { IconButton } from '@/shared/ui/icon-button'
import { Spinner } from '@/shared/ui/spinner'
import { ThemeToggle } from '@/shared/ui/theme-toggle'
import { useEditorStore } from './editor-store'
import { useAutoLayout } from './use-auto-layout'

/** A cluster of related actions: icons side by side, a hairline between clusters. */
function Group({ children }: { children: ReactNode }) {
  return <div className="flex items-center gap-0.5 not-first:border-l not-first:pl-1.5">{children}</div>
}

export type DiagramToolbarProps = {
  activeDiagram: DiagramInfo | undefined
  onImported: (result: ImportResult) => void
  /** Set when the document belongs to a project on the server; the playground has no snapshots to offer. */
  projectId?: string
}

/** The tools of the open diagram, by what they are for: change, files and versions, the editor itself. */
export function DiagramToolbar({ activeDiagram, onImported, projectId }: DiagramToolbarProps) {
  const activeDiagramId = activeDiagram?.id
  const { undo, role, provider, status, unsynced, synced } = useCollab()
  const waiting = !!provider && (status !== 'connected' || !synced || unsynced > 0)
  const { canUndo, canRedo } = useUndoState(undo)
  // A viewer must not write even locally: the server drops the update and only acknowledges what it applied, so a
  // rejected change would leave this tab reporting unsynced work forever (KI-033).
  const canEdit = role !== 'viewer'
  const openShortcuts = useEditorStore((state) => state.setShortcutsOpen)
  const inspectorShown = useEditorStore((state) => state.inspectorOpen && !state.aiPanelOpen)
  const setInspectorOpen = useEditorStore((state) => state.setInspectorOpen)
  const layout = useAutoLayout(activeDiagramId)

  return (
    <div className="flex shrink-0 items-center gap-1.5" role="toolbar" aria-label={messages.editor.toolbar}>
      <Group>
        <IconButton
          size="icon-sm"
          label={messages.diagram.undo}
          hint={messages.diagram.undoHint}
          disabled={!canEdit || !canUndo}
          onClick={() => undo.undo()}
        >
          <Undo2 />
        </IconButton>
        <IconButton
          size="icon-sm"
          label={messages.diagram.redo}
          hint={messages.diagram.redoHint}
          disabled={!canEdit || !canRedo}
          onClick={() => undo.redo()}
        >
          <Redo2 />
        </IconButton>
        <IconButton
          size="icon-sm"
          label={messages.diagram.autoLayout}
          hint={messages.diagram.autoLayoutHint}
          disabled={layout.busy || !canEdit || !activeDiagramId}
          onClick={() => void layout.run()}
        >
          {layout.busy ? <Spinner /> : <LayoutGrid />}
        </IconButton>
      </Group>
      <Group>
        <ImportButton onImported={onImported} />
        {projectId && <SnapshotsDialog projectId={projectId} />}
      </Group>
      <Group>
        {/* Reading the keyboard map changes nothing, so it stays open to a viewer. */}
        <IconButton
          size="icon-sm"
          label={messages.shortcuts.open}
          hint={`${messages.shortcuts.open} (?)`}
          data-testid="open-shortcuts"
          onClick={() => openShortcuts(true)}
        >
          <Keyboard />
        </IconButton>
        <IconButton
          size="icon-sm"
          label={messages.language.switchTo}
          hint={waiting ? messages.language.waitForSync : messages.language.switchTo}
          data-testid="language-toggle"
          aria-disabled={waiting}
          className="aria-disabled:opacity-50"
          onClick={() => {
            if (waiting || (!provider && !window.confirm(messages.language.reloadLocal))) return
            setLocale(locale === 'vi' ? 'en' : 'vi')
          }}
        >
          <Languages />
        </IconButton>
        <ThemeToggle size="icon-sm" />
        <IconButton
          size="icon-sm"
          label={inspectorShown ? messages.editor.inspectorHide : messages.editor.inspectorShow}
          aria-pressed={inspectorShown}
          data-testid="toggle-inspector"
          onClick={() => setInspectorOpen(!inspectorShown)}
        >
          <PanelRight />
        </IconButton>
      </Group>
    </div>
  )
}

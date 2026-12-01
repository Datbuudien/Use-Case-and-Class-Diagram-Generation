import type { RelationType } from '@uml/diagram-core'
import { create } from 'zustand'
import type { NewEdgeAnchors } from './canvas/connection'

/** Relation created when connecting two nodes: a fixed type, or the first type the rules allow. */
export type RelationTool = RelationType | 'auto'

export type Selection = { nodes: readonly string[]; edges: readonly string[] }

/** A pending extend relation waiting for its condition. */
export type ConditionRequest =
  | { kind: 'connect'; diagramId: string; source: string; target: string; anchors?: NewEdgeAnchors }
  | { kind: 'change'; diagramId: string; edgeKey: string }

const EMPTY_SELECTION: Selection = { nodes: [], edges: [] }

const sameKeys = (a: readonly string[], b: readonly string[]) =>
  a.length === b.length && a.every((key, index) => key === b[index])

// UI state only — diagram data lives in the Yjs document.
type EditorState = {
  /** Tab chosen by the user; the editor falls back to the first tab when it no longer exists. */
  activeDiagramId: string | null
  tool: RelationTool
  /** Node whose name is being edited inline. */
  editingKey: string | null
  selection: Selection
  conditionRequest: ConditionRequest | null
  /** The keyboard map, which is opened from the toolbar and from the keyboard itself. */
  shortcutsOpen: boolean
  /** The AI panel beside the canvas. */
  aiPanelOpen: boolean
  /** The getting-started guide over an empty diagram was closed; it stays closed until the page is reloaded. */
  tutorialDismissed: boolean
  /** Dragging on the empty canvas draws a selection box instead of moving the view. */
  selectMode: boolean
  /** The overview in the corner of the canvas; off until asked for. */
  minimapOpen: boolean
  setActiveDiagram: (diagramId: string | null) => void
  setTool: (tool: RelationTool) => void
  startEditing: (key: string) => void
  stopEditing: () => void
  setSelection: (selection: Selection) => void
  requestCondition: (request: ConditionRequest | null) => void
  setShortcutsOpen: (open: boolean) => void
  setAiPanelOpen: (open: boolean) => void
  setTutorialDismissed: (dismissed: boolean) => void
  setSelectMode: (selectMode: boolean) => void
  setMinimapOpen: (open: boolean) => void
}

export const useEditorStore = create<EditorState>()((set) => ({
  activeDiagramId: null,
  tool: 'auto',
  editingKey: null,
  selection: EMPTY_SELECTION,
  conditionRequest: null,
  shortcutsOpen: false,
  aiPanelOpen: false,
  tutorialDismissed: false,
  selectMode: false,
  minimapOpen: false,
  setActiveDiagram: (diagramId) =>
    set((state) =>
      state.activeDiagramId === diagramId
        ? state
        : { activeDiagramId: diagramId, selection: EMPTY_SELECTION, editingKey: null, tool: 'auto' },
    ),
  setTool: (tool) => set({ tool }),
  startEditing: (key) => set({ editingKey: key }),
  stopEditing: () => set({ editingKey: null }),
  setSelection: (selection) =>
    set((state) =>
      sameKeys(state.selection.nodes, selection.nodes) && sameKeys(state.selection.edges, selection.edges)
        ? state
        : { selection },
    ),
  requestCondition: (request) => set({ conditionRequest: request }),
  setShortcutsOpen: (shortcutsOpen) => set({ shortcutsOpen }),
  setAiPanelOpen: (aiPanelOpen) => set({ aiPanelOpen }),
  setTutorialDismissed: (tutorialDismissed) => set({ tutorialDismissed }),
  setSelectMode: (selectMode) => set({ selectMode }),
  setMinimapOpen: (minimapOpen) => set({ minimapOpen }),
}))

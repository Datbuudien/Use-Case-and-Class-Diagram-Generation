import type { RelationType } from '@uml/diagram-core'
import { create } from 'zustand'
import { readFlag, writeFlag } from '@/shared/lib/use-stored-flag'
import type { NewEdgeAnchors } from './canvas/connection'

/** From these widths up a side panel stands beside the canvas; below them it opens over it and starts closed. */
export const SIDEBAR_DOCKED = '(min-width: 1280px)'
export const INSPECTOR_DOCKED = '(min-width: 1024px)'

const SIDEBAR_KEY = 'uml-editor-sidebar'
const INSPECTOR_KEY = 'uml-editor-inspector'
const PROBLEMS_KEY = 'uml-editor-problems'

/** Without `matchMedia` (tests) the editor is laid out for a desktop. */
const fits = (query: string): boolean => window.matchMedia?.(query).matches ?? true

const panelsForWidth = () => ({
  sidebarOpen: fits(SIDEBAR_DOCKED) && readFlag(SIDEBAR_KEY, true),
  inspectorOpen: fits(INSPECTOR_DOCKED) && readFlag(INSPECTOR_KEY, true),
})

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
  /** The palette, the relation tools and the element list; closed it is a narrow rail. */
  sidebarOpen: boolean
  /** The properties of what is selected. It shares its place with the AI panel, which hides it while open. */
  inspectorOpen: boolean
  aiPanelOpen: boolean
  /** The list of lint problems, as opposed to only their number. */
  problemsOpen: boolean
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
  setSidebarOpen: (open: boolean) => void
  /** After acting on the canvas from a sidebar that lies over it, the sidebar gets out of the way. */
  leaveSidebar: () => void
  /** Opening the properties closes the AI panel: only one of the two takes room from the canvas. */
  setInspectorOpen: (open: boolean) => void
  setAiPanelOpen: (open: boolean) => void
  setProblemsOpen: (open: boolean) => void
  /** The window crossed one of the widths above. */
  fitPanelsToWidth: () => void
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
  ...panelsForWidth(),
  aiPanelOpen: false,
  problemsOpen: readFlag(PROBLEMS_KEY, true),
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
  setSidebarOpen: (sidebarOpen) => {
    if (fits(SIDEBAR_DOCKED)) writeFlag(SIDEBAR_KEY, sidebarOpen)
    set({ sidebarOpen })
  },
  leaveSidebar: () => {
    if (!fits(SIDEBAR_DOCKED)) set({ sidebarOpen: false })
  },
  setInspectorOpen: (inspectorOpen) => {
    if (fits(INSPECTOR_DOCKED)) writeFlag(INSPECTOR_KEY, inspectorOpen)
    set(inspectorOpen ? { inspectorOpen, aiPanelOpen: false } : { inspectorOpen })
  },
  setAiPanelOpen: (aiPanelOpen) => set({ aiPanelOpen }),
  setProblemsOpen: (problemsOpen) => {
    writeFlag(PROBLEMS_KEY, problemsOpen)
    set({ problemsOpen })
  },
  fitPanelsToWidth: () => set(panelsForWidth()),
  setTutorialDismissed: (tutorialDismissed) => set({ tutorialDismissed }),
  setSelectMode: (selectMode) => set({ selectMode }),
  setMinimapOpen: (minimapOpen) => set({ minimapOpen }),
}))

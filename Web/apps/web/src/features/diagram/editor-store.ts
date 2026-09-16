import { create } from 'zustand'

// UI state only — diagram data lives in the Yjs document.
type EditorState = {
  /** Tab chosen by the user; the editor falls back to the first tab when it no longer exists. */
  activeDiagramId: string | null
  setActiveDiagram: (diagramId: string | null) => void
}

export const useEditorStore = create<EditorState>()((set) => ({
  activeDiagramId: null,
  setActiveDiagram: (diagramId) => set({ activeDiagramId: diagramId }),
}))

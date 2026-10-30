import { create } from 'zustand'

/** A generation this tab asked for, waiting to be staged on the canvas of one diagram. */
export type RevealRequest = {
  jobId: string
  /** The person asked to spread the pile out (after auto layout, or keeping the layout the AI came with). */
  arrange: boolean
}

// UI state only: which diagrams should stage the elements a generation wrote. The positions themselves stay in the
// document; staging only changes how this tab draws them for a moment.
type RevealState = {
  reveals: Readonly<Record<string, RevealRequest>>
  request: (diagramIds: readonly string[], jobId: string) => void
  arrange: (diagramId: string) => void
  finish: (diagramId: string) => void
}

export const useRevealStore = create<RevealState>()((set) => ({
  reveals: {},
  request: (diagramIds, jobId) =>
    set((state) => ({
      reveals: { ...state.reveals, ...Object.fromEntries(diagramIds.map((id) => [id, { jobId, arrange: false }])) },
    })),
  arrange: (diagramId) =>
    set((state) => {
      const current = state.reveals[diagramId]
      if (!current || current.arrange) return state
      return { reveals: { ...state.reveals, [diagramId]: { ...current, arrange: true } } }
    }),
  finish: (diagramId) =>
    set((state) => {
      if (!(diagramId in state.reveals)) return state
      const { [diagramId]: _done, ...rest } = state.reveals
      return { reveals: rest }
    }),
}))

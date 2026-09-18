import { createContext, useContext } from 'react'

/** How long the elements of one AI batch stay marked on the canvas. */
export const HIGHLIGHT_MS = 8_000

export const NO_HIGHLIGHT: ReadonlySet<string> = new Set()

export const AiHighlightContext = createContext<ReadonlySet<string>>(NO_HIGHLIGHT)

/** Element keys written by a recent AI batch, for as long as they should stay marked. */
export const useAiHighlight = (): ReadonlySet<string> => useContext(AiHighlightContext)

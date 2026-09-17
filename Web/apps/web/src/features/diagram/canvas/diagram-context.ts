import type { DiagramSnapshot } from '@uml/diagram-core'
import { createContext, useContext } from 'react'
import type * as Y from 'yjs'

/** What node components need to run commands without receiving closures through node data. */
export type DiagramContextValue = {
  doc: Y.Doc
  diagramId: string
  snapshot: DiagramSnapshot
  canEdit: boolean
}

export const DiagramContext = createContext<DiagramContextValue | null>(null)

export function useDiagramContext(): DiagramContextValue {
  const value = useContext(DiagramContext)
  if (!value) throw new Error('useDiagramContext must be used inside a diagram workspace')
  return value
}

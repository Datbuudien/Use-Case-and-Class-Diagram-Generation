// React bindings for reading the shared document. Values are re-read lazily after a Yjs change and cached until
// the next one, which is what useSyncExternalStore requires.
import {
  findDiagram,
  getAiBatches,
  getDiagrams,
  listDiagrams,
  readDiagramSnapshot,
  type DiagramInfo,
  type DiagramSnapshot,
} from '@uml/diagram-core'
import { useMemo, useSyncExternalStore } from 'react'
import type * as Y from 'yjs'
import { readBatch, type AiBatch } from './ai-batches'

type Store<T> = { subscribe: (onChange: () => void) => () => void; getSnapshot: () => T }

function observedStore<T>(target: Pick<Y.Map<unknown>, 'observeDeep' | 'unobserveDeep'>, read: () => T): Store<T> {
  let stale = true
  let value: T
  return {
    subscribe(onChange) {
      const handler = () => {
        stale = true
        onChange()
      }
      target.observeDeep(handler)
      return () => target.unobserveDeep(handler)
    },
    getSnapshot() {
      if (stale) {
        value = read()
        stale = false
      }
      return value
    },
  }
}

/** Diagram tabs in document order. */
export function useDiagramList(doc: Y.Doc): DiagramInfo[] {
  const store = useMemo(() => observedStore(getDiagrams(doc), () => listDiagrams(doc)), [doc])
  return useSyncExternalStore(store.subscribe, store.getSnapshot)
}

/** Ordered plain snapshot of one diagram, or null when it does not exist (e.g. just replaced). */
export function useDiagramSnapshot(doc: Y.Doc, diagramId: string): DiagramSnapshot | null {
  const store = useMemo(
    () =>
      observedStore(getDiagrams(doc), () => (findDiagram(doc, diagramId) ? readDiagramSnapshot(doc, diagramId) : null)),
    [doc, diagramId],
  )
  return useSyncExternalStore(store.subscribe, store.getSnapshot)
}

export type UndoState = { canUndo: boolean; canRedo: boolean }

const UNDO_EVENTS = ['stack-item-added', 'stack-item-popped', 'stack-cleared'] as const

function undoStateStore(undo: Y.UndoManager): Store<UndoState> {
  let value: UndoState = { canUndo: false, canRedo: false }
  return {
    subscribe(onChange) {
      for (const event of UNDO_EVENTS) undo.on(event, onChange)
      return () => {
        for (const event of UNDO_EVENTS) undo.off(event, onChange)
      }
    },
    getSnapshot() {
      const canUndo = undo.undoStack.length > 0
      const canRedo = undo.redoStack.length > 0
      if (canUndo !== value.canUndo || canRedo !== value.canRedo) value = { canUndo, canRedo }
      return value
    },
  }
}

export function useUndoState(undo: Y.UndoManager): UndoState {
  const store = useMemo(() => undoStateStore(undo), [undo])
  return useSyncExternalStore(store.subscribe, store.getSnapshot)
}

/** Every AI batch the document still holds (the collaboration service drops old ones), newest first. */
export function useAiBatches(doc: Y.Doc): AiBatch[] {
  const store = useMemo(
    () =>
      observedStore(getAiBatches(doc), () =>
        [...getAiBatches(doc).entries()]
          .flatMap(([id, record]) => readBatch(id, record) ?? [])
          .sort((a, b) => b.at - a.at),
      ),
    [doc],
  )
  return useSyncExternalStore(store.subscribe, store.getSnapshot)
}

import * as Y from 'yjs'
import {
  createDiagram,
  exportDiagram,
  lintDiagram,
  readDiagramSnapshot,
  type ClassifierNodeSnapshot,
  type DiagramError,
  type DiagramErrorCode,
  type EdgeSnapshot,
} from '../../src'

export function emptyDoc(type: 'usecase' | 'class') {
  const doc = new Y.Doc()
  const id = createDiagram(doc, { type, name: type === 'usecase' ? 'Library' : 'Model' })
  return { doc, id }
}

export const lintOf = (doc: Y.Doc, id: string) => {
  const { type, ir } = exportDiagram(doc, id)
  return lintDiagram(type, ir)
}

export const codesOf = (doc: Y.Doc, id: string) => lintOf(doc, id).map((error) => error.code)

export const classifier = (doc: Y.Doc, id: string, key: string): ClassifierNodeSnapshot => {
  const node = readDiagramSnapshot(doc, id).nodes.find((candidate) => candidate.key === key)
  if (node?.nodeType !== 'classifier') throw new Error(`no classifier ${key}`)
  return node
}

export const edge = (doc: Y.Doc, id: string, key: string): EdgeSnapshot => {
  const found = readDiagramSnapshot(doc, id).edges.find((candidate) => candidate.key === key)
  if (!found) throw new Error(`no edge ${key}`)
  return found
}

export const edgesOf = (doc: Y.Doc, id: string) => readDiagramSnapshot(doc, id).edges

/** Runs `action` and returns the DiagramError code it throws. */
export function errorCode(action: () => unknown): DiagramErrorCode | undefined {
  try {
    action()
  } catch (error) {
    return (error as DiagramError).code
  }
  return undefined
}

/** Two documents that exchange every update, like two browsers on the same project. */
export function linkedDocs() {
  const a = new Y.Doc()
  const b = new Y.Doc()
  let connected = true
  const forward = (target: Y.Doc) => (update: Uint8Array, origin: unknown) => {
    if (connected && origin !== 'remote') Y.applyUpdate(target, update, 'remote')
  }
  a.on('update', forward(b))
  b.on('update', forward(a))
  return {
    a,
    b,
    disconnect: () => {
      connected = false
    },
    reconnect: () => {
      connected = true
      Y.applyUpdate(a, Y.encodeStateAsUpdate(b, Y.encodeStateVector(a)), 'remote')
      Y.applyUpdate(b, Y.encodeStateAsUpdate(a, Y.encodeStateVector(b)), 'remote')
    },
  }
}

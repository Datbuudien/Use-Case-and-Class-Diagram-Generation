import {
  addActor,
  addClassifier,
  addUseCase,
  CLASS_RELATION_TYPES,
  USECASE_RELATION_TYPES,
  type DiagramType,
  type RelationType,
} from '@uml/diagram-core'
import type * as Y from 'yjs'

export type PaletteKind = 'actor' | 'usecase' | 'class' | 'interface' | 'enum'

/** Data type carried by a palette item dragged onto the canvas. */
export const PALETTE_MIME = 'application/x-uml-palette'

export const PALETTE_ITEMS: Record<DiagramType, readonly PaletteKind[]> = {
  usecase: ['actor', 'usecase'],
  class: ['class', 'interface', 'enum'],
}

export const RELATION_TOOLS: Record<DiagramType, readonly RelationType[]> = {
  usecase: USECASE_RELATION_TYPES,
  class: CLASS_RELATION_TYPES,
}

/** Rough size, only used to centre a new node on the drop point. */
const APPROXIMATE_SIZE: Record<PaletteKind, { w: number; h: number }> = {
  actor: { w: 96, h: 100 },
  usecase: { w: 150, h: 64 },
  class: { w: 170, h: 80 },
  interface: { w: 170, h: 90 },
  enum: { w: 170, h: 70 },
}

export const isPaletteKind = (value: string): value is PaletteKind =>
  value === 'actor' || value === 'usecase' || value === 'class' || value === 'interface' || value === 'enum'

type Box = { x: number; y: number; w: number; h: number }

/** Clearance kept around existing nodes when choosing where a clicked palette item goes. */
const CLEARANCE = 24

/**
 * The first point on a diagonal walk from `center` where a new node (largest approximate size) would not touch
 * any existing node; `center` itself when the view is crowded all the way.
 */
export function freeSpot(center: { x: number; y: number }, boxes: readonly Box[]): { x: number; y: number } {
  const w = 170 + CLEARANCE
  const h = 100 + CLEARANCE
  for (let step = 0; step < 20; step += 1) {
    const candidate = { x: center.x + step * 48, y: center.y + step * 48 }
    const left = candidate.x - w / 2
    const top = candidate.y - h / 2
    const hit = boxes.some((box) => left < box.x + box.w && box.x < left + w && top < box.y + box.h && box.y < top + h)
    if (!hit) return candidate
  }
  return center
}

/** Adds a node centred on a flow position, in one undoable step. Returns the new node key. */
export function addPaletteNode(
  doc: Y.Doc,
  diagramId: string,
  kind: PaletteKind,
  center: { x: number; y: number },
): string {
  const size = APPROXIMATE_SIZE[kind]
  const at = { x: center.x - size.w / 2, y: center.y - size.h / 2 }
  switch (kind) {
    case 'actor':
      return addActor(doc, diagramId, { at })
    case 'usecase':
      return addUseCase(doc, diagramId, { at })
    default:
      return addClassifier(doc, diagramId, { kind, at })
  }
}

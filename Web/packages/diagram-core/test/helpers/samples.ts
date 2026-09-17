// Distilled samples (IR v1.2 source of truth) and helpers to build documents from them.
import { readdirSync, readFileSync } from 'node:fs'
import path from 'node:path'
import * as Y from 'yjs'
import { applyIr, createDiagram, type ClassDiagram, type DiagramType, type UseCaseDiagram } from '../../src'
import { contractSourceDir, SAMPLES_SUBDIR } from '../contract/source'

export type Sample = { file: string; usecase: UseCaseDiagram; class: ClassDiagram }

export function loadSamples(): Sample[] {
  const dir = path.join(contractSourceDir(), SAMPLES_SUBDIR)
  return readdirSync(dir)
    .filter((name) => /^sample_\d+\.json$/.test(name))
    .sort()
    .map((file) => {
      const raw = JSON.parse(readFileSync(path.join(dir, file), 'utf8')) as {
        usecase: UseCaseDiagram
        class: ClassDiagram
      }
      return { file, usecase: raw.usecase, class: raw.class }
    })
}

const renumber = <T extends { id: string }>(items: readonly T[], prefix: string, ids: Map<string, string>): T[] =>
  items.map((item, index) => {
    ids.set(item.id, `${prefix}${index + 1}`)
    return { ...item, id: `${prefix}${index + 1}` }
  })

/** Ids renumbered in array order with every reference remapped — the id scheme exportDiagram produces. */
export function normalizeIds<T extends UseCaseDiagram | ClassDiagram>(type: DiagramType, ir: T): T {
  const ids = new Map<string, string>()
  const ref = (id: string) => ids.get(id) ?? id
  if (type === 'usecase') {
    const u = ir as UseCaseDiagram
    const actors = renumber(u.actors, 'a', ids)
    const useCases = renumber(u.useCases, 'uc', ids)
    const relations = renumber(u.relations, 'r', ids)
    return {
      ...u,
      actors,
      useCases,
      relations: relations.map((r, i) => ({ ...r, from: ref(u.relations[i]!.from), to: ref(u.relations[i]!.to) })),
      constraints: renumber(u.constraints, 'k', ids).map((k, i) => ({ ...k, target: ref(u.constraints[i]!.target) })),
    } as T
  }
  const c = ir as ClassDiagram
  const classes = renumber(c.classes, 'c', ids)
  const relations = renumber(c.relations, 'e', ids)
  return {
    ...c,
    classes,
    relations: relations.map((r, i) => ({ ...r, from: ref(c.relations[i]!.from), to: ref(c.relations[i]!.to) })),
    constraints: renumber(c.constraints, 'k', ids).map((k, i) => ({ ...k, target: ref(c.constraints[i]!.target) })),
  } as T
}

/** A fresh document holding both diagrams of a sample. */
export function docFromSample(sample: Sample) {
  const doc = new Y.Doc()
  const usecaseId = createDiagram(doc, { type: 'usecase', name: 'Use Case', systemName: sample.usecase.system.name })
  const classId = createDiagram(doc, { type: 'class', name: 'Class' })
  applyIr(doc, usecaseId, sample.usecase, { mode: 'replace' })
  applyIr(doc, classId, sample.class, { mode: 'replace' })
  return { doc, usecaseId, classId }
}

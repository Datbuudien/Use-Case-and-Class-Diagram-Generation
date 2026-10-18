import { addActor, createDiagram, createUndoManager, initDoc, listDiagrams } from '@uml/diagram-core'
import { describe, expect, it } from 'vitest'
import * as Y from 'yjs'
import { planNewTabs, planReplace, removeUnusedTabs } from './generate-plan'

function project() {
  const doc = new Y.Doc()
  initDoc(doc, 'init')
  const usecase = createDiagram(doc, { type: 'usecase', name: 'Use Case' }, 'init')
  return { doc, usecase }
}

describe('where a generation goes', () => {
  it('replaces the open diagram of a kind, else the first of it, and only asks when there is content', () => {
    const { doc, usecase } = project()
    const second = createDiagram(doc, { type: 'usecase', name: 'Second' }, 'init')

    const plan = planReplace(doc, ['usecase', 'class'])
    // No class diagram yet: the collaboration service creates one.
    expect(plan.diagramIds).toEqual({ usecase })
    expect(plan.overwrites).toEqual([])
    expect(planReplace(doc, ['usecase'], second).diagramIds.usecase).toBe(second)

    addActor(doc, usecase, { name: 'Member' })
    expect(planReplace(doc, ['usecase']).overwrites).toEqual([usecase])
  })

  it('creates one empty tab per target outside the undo history, and removes them when unused', () => {
    const { doc } = project()
    const undo = createUndoManager(doc)
    const before = listDiagrams(doc).length

    const plan = planNewTabs(doc, ['usecase', 'class'])
    expect(plan.createdTabs).toHaveLength(2)
    expect(listDiagrams(doc)).toHaveLength(before + 2)
    expect(listDiagrams(doc).find((d) => d.id === plan.diagramIds.class)?.type).toBe('class')
    expect(undo.canUndo()).toBe(false)

    removeUnusedTabs(doc, plan.createdTabs)
    expect(listDiagrams(doc)).toHaveLength(before)
  })

  it('keeps a new tab somebody has drawn in meanwhile', () => {
    const { doc } = project()
    const plan = planNewTabs(doc, ['usecase'])
    addActor(doc, plan.diagramIds.usecase!, { name: 'Member' })
    removeUnusedTabs(doc, plan.createdTabs)
    expect(listDiagrams(doc).some((d) => d.id === plan.diagramIds.usecase)).toBe(true)
  })
})

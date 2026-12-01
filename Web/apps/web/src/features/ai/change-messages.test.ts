import { describe, expect, it } from 'vitest'
import { ChangeSchema, type Change } from '@/features/collab'
import { messages } from '@/messages'
import { changeMessage, changeRows } from './change-messages'

describe('change messages', () => {
  it('says what happened, to what kind of element, by its own name', () => {
    expect(changeMessage({ op: 'added', kind: 'class', name: 'Payment' })).toBe('Đã thêm class Payment')
    expect(changeMessage({ op: 'updated', kind: 'usecase', name: 'Borrow Book' })).toBe(
      'Đã cập nhật use case Borrow Book',
    )
    expect(changeMessage({ op: 'deleted', kind: 'relation', name: 'association' })).toBe('Đã xoá quan hệ association')
    expect(changeMessage({ op: 'added', kind: 'attribute', name: 'total' })).toBe('Đã thêm thuộc tính total')
  })

  it('has words for every operation and kind of the change set', () => {
    const shape = ChangeSchema.shape
    for (const op of shape.op.options) expect(messages.ai.ops[op]).toBeTruthy()
    for (const kind of shape.kind.options) expect(messages.ai.kinds[kind]).toBeTruthy()
  })

  it('keeps the name exactly as the change set has it', () => {
    const name = 'Thủ thư <b>&amp;</b>'
    expect(changeMessage({ op: 'added', kind: 'actor', name })).toBe(`Đã thêm actor ${name}`)
  })

  it('reads without a name', () => {
    expect(changeMessage({ op: 'updated', kind: 'system', name: '' })).toBe('Đã cập nhật hệ thống')
  })
})

const change = (op: Change['op'], kind: Change['kind'], ref: string, diagram: Change['diagram'] = 'class'): Change => ({
  op,
  diagram,
  diagramId: `d-${diagram}`,
  kind,
  ref,
  name: kind === 'relation' ? 'association' : ref.toUpperCase(),
})

describe('change rows', () => {
  it('tells a run of relation changes as one line and keeps the order of the change set', () => {
    const rows = changeRows([
      change('added', 'class', 'c1'),
      change('added', 'relation', 'e1'),
      change('added', 'relation', 'e2'),
      change('added', 'relation', 'e3'),
      change('added', 'class', 'c2'),
    ])
    expect(rows.map((row) => row.text)).toEqual(['Đã thêm class C1', 'Đã thêm 3 quan hệ', 'Đã thêm class C2'])
    expect(rows[1]).toMatchObject({ op: 'added', kind: 'relation', diagram: 'class', refs: ['e1', 'e2', 'e3'] })
  })

  it('keeps one relation as a sentence of its own', () => {
    expect(changeRows([change('deleted', 'relation', 'e4')]).map((row) => row.text)).toEqual([
      'Đã xoá quan hệ association',
    ])
  })

  it('does not fold relations of another operation or another diagram', () => {
    const rows = changeRows([
      change('added', 'relation', 'e1'),
      change('deleted', 'relation', 'e2'),
      change('deleted', 'relation', 'r1', 'usecase'),
      change('deleted', 'relation', 'r2', 'usecase'),
    ])
    expect(rows.map((row) => row.refs)).toEqual([['e1'], ['e2'], ['r1', 'r2']])
  })

  it('does not fold relations that something else separates', () => {
    const rows = changeRows([
      change('added', 'relation', 'e1'),
      change('added', 'class', 'c1'),
      change('added', 'relation', 'e2'),
    ])
    expect(rows).toHaveLength(3)
    expect(new Set(rows.map((row) => row.key)).size).toBe(3)
  })
})

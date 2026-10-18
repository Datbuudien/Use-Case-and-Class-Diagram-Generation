import { describe, expect, it } from 'vitest'
import { ChangeSchema } from '@/features/collab'
import { messages } from '@/messages/vi'
import { changeMessage } from './change-messages'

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

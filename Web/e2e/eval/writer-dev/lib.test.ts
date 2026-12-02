// node --test (through tsx): npx tsx --test eval/writer-dev/lib.test.ts
import assert from 'node:assert/strict'
import { describe, it } from 'node:test'
import { loadRequestSet } from '../short-requests/lib'
import { actionFamilies, DEV_REQUESTS_FILE, nearDuplicates, objectOf, personRules, sections } from './lib'

describe('the dev requests', () => {
  it('are 5 English and 5 Vietnamese short requests with domain terms and no answer sheets', () => {
    const { requests, protocol } = loadRequestSet(DEV_REQUESTS_FILE)
    assert.equal(protocol, '2026-12-02-writer-1.1-dev.md')
    assert.deepEqual(
      requests.map((r) => r.language),
      ['en', 'en', 'en', 'en', 'en', 'vi', 'vi', 'vi', 'vi', 'vi'],
    )
    assert.ok(requests.every((r) => r.answers === undefined && r.terms.length > 0))
  })
})

describe('(a) near-duplicate use cases', () => {
  it('finds the duplicates of the coffee shop draft (KI-103)', () => {
    const names = ['Manage Bills', 'Create Bill', 'Update Inventory', 'Track Inventory', 'Manage Inventory', 'Pay Bill']
    const { pairs, groups } = nearDuplicates(names)
    assert.deepEqual(groups, [
      { object: 'bill', names: ['Manage Bills', 'Create Bill'] },
      { object: 'inventory', names: ['Update Inventory', 'Track Inventory', 'Manage Inventory'] },
    ])
    assert.equal(pairs, 1 + 3)
  })

  it('removes generic verbs, filler words and plural -s; keeps concrete verbs', () => {
    assert.equal(objectOf('View the Order History'), 'order history')
    assert.equal(objectOf('Cancel Booking'), 'cancel booking')
    assert.equal(objectOf('Manage Classes'), 'class')
    assert.equal(objectOf('Process Inventories'), 'inventory')
    assert.equal(objectOf('Update Status'), 'status')
    assert.equal(objectOf('Quản lý hóa đơn'), 'hóa đơn')
    assert.equal(objectOf('Tạo hóa đơn'), 'hóa đơn')
    assert.equal(objectOf('Theo dõi tồn kho'), 'tồn kho')
    assert.equal(objectOf('Xem'), '')
  })

  it('counts nothing for distinct functions or names that are only a generic verb', () => {
    assert.deepEqual(nearDuplicates(['Book Desk', 'Cancel Booking', 'Pay Membership', 'View', 'Manage']), {
      pairs: 0,
      groups: [],
    })
    assert.equal(nearDuplicates(['Quản lý hóa đơn', 'Tạo hóa đơn', 'Thanh toán hóa đơn']).pairs, 1)
  })
})

describe('(b) rules that need a person without an action bullet', () => {
  const draftVi = [
    'Quy trình của Chủ quán (Owner Workflow):',
    '* Chủ quán tạo và quản lý hóa đơn.',
    '* Chủ quán thêm món vào thực đơn với tên và giá.',
    '',
    'Quy trình của Nhân viên:',
    '* Nhân viên tạo hóa đơn cho khách.',
    '* Nhân viên xác nhận hóa đơn trước khi in.',
    '',
    'Quy tắc nghiệp vụ:',
    '* Chỉ chủ quán mới được cấp quyền cho nhân viên.',
    '* Hóa đơn phải được xác nhận trước khi in.',
    '* Mỗi món có giá lớn hơn 0.',
    '* Hóa đơn đã thanh toán không thể huỷ.',
  ].join('\n')

  it('splits role bullets from rule bullets', () => {
    const { roleBullets, ruleBullets } = sections(draftVi)
    assert.equal(roleBullets.length, 4)
    assert.equal(ruleBullets.length, 4)
    assert.equal(ruleBullets[0], 'Chỉ chủ quán mới được cấp quyền cho nhân viên.')
  })

  it('counts the grant and the cancel rules (no action bullet) but not the confirm rule (one exists)', () => {
    const { rules, missing } = personRules(draftVi)
    assert.equal(rules, 3)
    assert.deepEqual(missing, [
      { rule: 'Chỉ chủ quán mới được cấp quyền cho nhân viên.', families: ['grant'] },
      { rule: 'Hóa đơn đã thanh toán không thể huỷ.', families: ['cancel'] },
    ])
  })

  it('reads English drafts and both spellings of hủy', () => {
    const draftEn = [
      'Member Workflow:',
      '* A member books a desk for a day.',
      '* A member cancels a booking that has not started.',
      '',
      'Manager Workflow:',
      '* The manager approves a new member, which sets the membership to ACTIVE.',
      '',
      'Business Rules:',
      '* A membership is PENDING until a manager approves it.',
      '* A booking can be cancelled up to one hour before it starts.',
      '* A refund needs the confirmation of the manager.',
      '* A desk holds one booking per day.',
    ].join('\n')
    assert.deepEqual(personRules(draftEn), {
      rules: 3,
      missing: [{ rule: 'A refund needs the confirmation of the manager.', families: ['confirm'] }],
    })
    assert.deepEqual(actionFamilies('Đơn bị hủy'), ['cancel'])
    assert.deepEqual(actionFamilies('Đơn bị huỷ'), ['cancel'])
    assert.deepEqual(actionFamilies('Quản lý phê duyệt và từ chối đơn'), ['approve', 'reject'])
    assert.deepEqual(actionFamilies('A disapproved request'), [])
  })

  it('a draft without a rules section has no such rules', () => {
    assert.deepEqual(personRules('Member Workflow:\n* A member cancels a booking.'), { rules: 0, missing: [] })
  })
})

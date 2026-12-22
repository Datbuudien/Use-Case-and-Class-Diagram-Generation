import { describe, expect, it } from 'vitest'
import type { Project } from './api'
import { arrangeProjects } from './arrange'

const project = (name: string, created: number, updated: number): Project => ({
  id: name,
  name,
  ownerId: 'u1',
  visibility: 'private',
  role: 'owner',
  createdAt: `2026-09-${String(created).padStart(2, '0')}T08:00:00Z`,
  updatedAt: `2026-09-${String(updated).padStart(2, '0')}T08:00:00Z`,
})

const PROJECTS = [
  project('Quản lý thư viện', 1, 20),
  project('Đặt vé xem phim', 3, 10),
  project('Bãi giữ xe 10', 2, 15),
  project('Bãi giữ xe 2', 4, 5),
]

const names = (query: string, sort: 'updated' | 'created' | 'name') =>
  arrangeProjects(PROJECTS, query, sort).map((item) => item.name)

describe('arrangeProjects', () => {
  it('finds a name typed without diacritics, in any case', () => {
    expect(names('THU VIEN', 'updated')).toEqual(['Quản lý thư viện'])
    expect(names(' dat ve ', 'updated')).toEqual(['Đặt vé xem phim'])
    expect(names('kho hàng', 'updated')).toEqual([])
  })

  it('orders by last edit, by creation or by name', () => {
    expect(names('', 'updated')[0]).toBe('Quản lý thư viện')
    expect(names('', 'created')[0]).toBe('Bãi giữ xe 2')
    expect(names('', 'name')).toEqual(['Bãi giữ xe 2', 'Bãi giữ xe 10', 'Đặt vé xem phim', 'Quản lý thư viện'])
  })

  it('leaves the list it was given alone', () => {
    const before = [...PROJECTS]
    arrangeProjects(PROJECTS, '', 'name')
    expect(PROJECTS).toEqual(before)
  })
})

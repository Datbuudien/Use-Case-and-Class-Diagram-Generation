import { localeTag } from '@/shared/lib/locale'
import type { Project } from './api'

export type ProjectSort = 'updated' | 'created' | 'name'

/** Case and Vietnamese diacritics do not matter when looking for a name: "thu vien" finds "Thư viện". */
const plain = (text: string): string => text.normalize('NFD').replace(/\p{M}/gu, '').replace(/đ/gi, 'd').toLowerCase()

const byName = new Intl.Collator(localeTag, { numeric: true, sensitivity: 'base' })

const COMPARE: Record<ProjectSort, (a: Project, b: Project) => number> = {
  updated: (a, b) => Date.parse(b.updatedAt) - Date.parse(a.updatedAt),
  created: (a, b) => Date.parse(b.createdAt) - Date.parse(a.createdAt),
  name: (a, b) => byName.compare(a.name, b.name),
}

/** The projects whose name contains `query`, in the order asked for. */
export function arrangeProjects(projects: readonly Project[], query: string, sort: ProjectSort): Project[] {
  const wanted = plain(query.trim())
  return projects.filter((project) => plain(project.name).includes(wanted)).sort(COMPARE[sort])
}

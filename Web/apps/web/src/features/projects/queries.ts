import { useQuery } from '@tanstack/react-query'
import { queryKeys } from '@/shared/api/query-keys'
import { getProject, listProjects, type Project } from './api'

/** Owned and shared projects arrive together; the page splits them by the role the caller has. */
export function useProjects() {
  return useQuery({ queryKey: queryKeys.projects, queryFn: listProjects })
}

/** One project, for the editor header. The role shown here is confirmed again by the collaboration socket. */
export function useProject(projectId: string) {
  return useQuery({ queryKey: queryKeys.project(projectId), queryFn: () => getProject(projectId) })
}

export const ownedBy = (projects: Project[]): Project[] => projects.filter((project) => project.role === 'owner')

export const sharedWith = (projects: Project[]): Project[] => projects.filter((project) => project.role !== 'owner')

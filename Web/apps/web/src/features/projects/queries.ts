import { useMemo } from 'react'
import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { queryKeys } from '@/shared/api/query-keys'
import {
  changeMemberRole,
  createProject,
  createShareLink,
  deleteProject,
  getProject,
  listProjects,
  listShareLinks,
  redeemShare,
  removeMember,
  renameProject,
  revokeShareLink,
  type Project,
  type ProjectRole,
  type SharedRole,
} from './api'

/** Owned and shared projects arrive together; the page splits them by the role the caller has. */
export function useProjects() {
  return useQuery({ queryKey: queryKeys.projects, queryFn: listProjects })
}

/** One project, for the editor header. The role shown here is confirmed again by the collaboration socket. */
export function useProject(projectId: string) {
  return useQuery({ queryKey: queryKeys.project(projectId), queryFn: () => getProject(projectId) })
}

/**
 * The emails of a project's members by account id, to name the authors of snapshots and AI runs. It reads the same
 * project the editor header does, so it costs no request of its own there.
 */
export function useMemberEmails(projectId: string): ReadonlyMap<string, string> {
  const project = useProject(projectId)
  return useMemo(
    () =>
      new Map(
        project.data?.members.flatMap((member) => (member.email ? [[member.userId, member.email] as const] : [])),
      ),
    [project.data],
  )
}

/** Only fetched while the share dialog is open: nobody else needs the invitation links of a project. */
export function useProjectDetail(projectId: string, enabled: boolean) {
  return useQuery({ queryKey: queryKeys.project(projectId), queryFn: () => getProject(projectId), enabled })
}

export function useShareLinks(projectId: string, enabled: boolean) {
  return useQuery({ queryKey: queryKeys.shareLinks(projectId), queryFn: () => listShareLinks(projectId), enabled })
}

export function useCreateProject() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (name: string) => createProject(name),
    onSuccess: () => invalidateList(queryClient),
  })
}

export function useRenameProject() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ projectId, name }: { projectId: string; name: string }) => renameProject(projectId, name),
    onSuccess: (project) => invalidateProject(queryClient, project.id),
  })
}

export function useDeleteProject() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (projectId: string) => deleteProject(projectId),
    // The detail of a project that no longer exists would only answer 404 from now on.
    onSuccess: (_result, projectId) => {
      queryClient.removeQueries({ queryKey: queryKeys.project(projectId) })
      return invalidateList(queryClient)
    },
  })
}

/**
 * Leaving is removing yourself, the same endpoint an owner uses on somebody else. An owner cannot leave a project
 * that would be left without one; the server refuses that and the message explains it.
 */
export function useLeaveProject() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ projectId, userId }: { projectId: string; userId: string }) => removeMember(projectId, userId),
    onSuccess: (_result, { projectId }) => {
      queryClient.removeQueries({ queryKey: queryKeys.project(projectId) })
      return invalidateList(queryClient)
    },
  })
}

export function useCreateShareLink(projectId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ role, expiresInDays }: { role: SharedRole; expiresInDays: number }) =>
      createShareLink(projectId, role, expiresInDays),
    // The first link makes the project visible by link: the list shows that.
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: queryKeys.shareLinks(projectId) })
      await invalidateList(queryClient)
    },
  })
}

export function useRevokeShareLink(projectId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (linkId: string) => revokeShareLink(projectId, linkId),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: queryKeys.shareLinks(projectId) })
      await invalidateList(queryClient)
    },
  })
}

export function useChangeMemberRole(projectId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ userId, role }: { userId: string; role: ProjectRole }) => changeMemberRole(projectId, userId, role),
    onSuccess: () => invalidateProject(queryClient, projectId),
  })
}

export function useRemoveMember(projectId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (userId: string) => removeMember(projectId, userId),
    onSuccess: () => invalidateProject(queryClient, projectId),
  })
}

/** Accepting an invitation adds a project to the list, so that list has to be read again. */
export function useRedeemShare() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (token: string) => redeemShare(token),
    onSuccess: () => invalidateList(queryClient),
  })
}

export const ownedBy = (projects: Project[]): Project[] => projects.filter((project) => project.role === 'owner')

export const sharedWith = (projects: Project[]): Project[] => projects.filter((project) => project.role !== 'owner')

const invalidateList = (queryClient: QueryClient) => queryClient.invalidateQueries({ queryKey: queryKeys.projects })

/**
 * `queryKeys.project(id)` starts with `queryKeys.projects`, so invalidating the list on its own would already reach
 * the detail; both are named here so a later change to the key shape cannot silently stop refreshing one of them.
 */
async function invalidateProject(queryClient: QueryClient, projectId: string) {
  await queryClient.invalidateQueries({ queryKey: queryKeys.project(projectId) })
  await invalidateList(queryClient)
}

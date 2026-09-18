import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { queryKeys } from '@/shared/api/query-keys'
import { createSnapshot, listSnapshots, restoreSnapshot } from './api'

/** Only fetched while the dialog is open: a list of snapshots is of no interest to somebody who is drawing. */
export function useSnapshots(projectId: string, enabled: boolean) {
  return useQuery({ queryKey: queryKeys.snapshots(projectId), queryFn: () => listSnapshots(projectId), enabled })
}

export function useCreateSnapshot(projectId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => createSnapshot(projectId),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.snapshots(projectId) }),
  })
}

/** A restore takes a snapshot of what it replaced, so the list has one more entry afterwards. */
export function useRestoreSnapshot(projectId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (snapshotId: string) => restoreSnapshot(projectId, snapshotId),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.snapshots(projectId) }),
  })
}

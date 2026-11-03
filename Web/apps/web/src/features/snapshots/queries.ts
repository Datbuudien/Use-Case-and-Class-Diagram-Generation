import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { queryKeys } from '@/shared/api/query-keys'
import {
  createSnapshot,
  getSnapshot,
  listSnapshots,
  overwriteSnapshot,
  renameSnapshot,
  restoreSnapshot,
  type SnapshotText,
} from './api'

/** Only fetched while the dialog is open: a list of snapshots is of no interest to somebody who is drawing. */
export function useSnapshots(projectId: string, enabled: boolean) {
  return useQuery({ queryKey: queryKeys.snapshots(projectId), queryFn: () => listSnapshots(projectId), enabled })
}

/** The IR of the snapshot picked in the tree. Its content only changes when it is overwritten, which refetches. */
export function useSnapshotDetail(projectId: string, snapshotId: string | null) {
  return useQuery({
    queryKey: [...queryKeys.snapshots(projectId), snapshotId],
    queryFn: () => getSnapshot(projectId, snapshotId!),
    enabled: snapshotId !== null,
  })
}

export type SaveRequest = SnapshotText & { overwrite: string | null }

/** A new snapshot, or the newest manual one overwritten in place when `overwrite` names it. */
export function useSaveSnapshot(projectId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ overwrite, ...text }: SaveRequest) =>
      overwrite === null ? createSnapshot(projectId, text) : overwriteSnapshot(projectId, overwrite, text),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.snapshots(projectId) }),
  })
}

export function useRenameSnapshot(projectId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ snapshotId, ...text }: SnapshotText & { snapshotId: string }) =>
      renameSnapshot(projectId, snapshotId, text),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.snapshots(projectId) }),
  })
}

/** The head moves to the restored snapshot, and a kept state is one more node, so the tree is read again. */
export function useRestoreSnapshot(projectId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ snapshotId, save }: { snapshotId: string; save: SnapshotText | null }) =>
      restoreSnapshot(projectId, snapshotId, save),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.snapshots(projectId) }),
  })
}

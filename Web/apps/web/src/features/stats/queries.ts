import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { queryKeys } from '@/shared/api/query-keys'
import {
  clearUserQuota,
  getMyQuota,
  getMyUsage,
  getOverview,
  getQuotaLimits,
  getUserQuota,
  setUserQuota,
  type DayRange,
} from './api'

/** Usage events reach the stats service a moment after the call; a minute keeps the page close without polling. */
const STATS_STALE_MS = 60_000

export function useMyUsage(range: DayRange) {
  return useQuery({
    queryKey: queryKeys.myUsage(range.from, range.to),
    queryFn: () => getMyUsage(range),
    staleTime: STATS_STALE_MS,
    // Switching the range keeps the previous chart on screen until the new one has arrived.
    placeholderData: keepPreviousData,
  })
}

/**
 * Today's quota. Asked again whenever the window regains focus (the default), and invalidated by the AI panel after
 * every run, so the banner follows what the services will decide on the next request.
 */
export function useMyQuota() {
  return useQuery({ queryKey: queryKeys.myQuota, queryFn: getMyQuota })
}

export function useOverview(range: DayRange) {
  return useQuery({
    queryKey: queryKeys.adminOverview(range.from, range.to),
    queryFn: () => getOverview(range),
    staleTime: STATS_STALE_MS,
    placeholderData: keepPreviousData,
  })
}

/** Changed only through {@link useSaveQuota}, which invalidates it; picking another account must not ask again. */
export function useQuotaLimits() {
  return useQuery({ queryKey: queryKeys.adminQuotas, queryFn: getQuotaLimits, staleTime: STATS_STALE_MS })
}

/** One user's quota today, for the editor; nothing is asked until a well-formed id has been entered. */
export function useUserQuota(userId: string | null) {
  return useQuery({
    queryKey: queryKeys.adminUserQuota(userId ?? ''),
    queryFn: () => getUserQuota(userId ?? ''),
    enabled: userId !== null,
  })
}

/** Sets (a number) or clears (null) one user's own limit. */
export function useSaveQuota() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ userId, limit }: { userId: string; limit: number | null }) =>
      limit === null ? clearUserQuota(userId) : setUserQuota(userId, limit),
    onSuccess: async (quota) => {
      queryClient.setQueryData(queryKeys.adminUserQuota(quota.userId), quota)
      // The overrides list, and the admin's own banner if they just changed their own limit.
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: queryKeys.adminQuotas, exact: true }),
        queryClient.invalidateQueries({ queryKey: queryKeys.myQuota }),
      ])
    },
  })
}

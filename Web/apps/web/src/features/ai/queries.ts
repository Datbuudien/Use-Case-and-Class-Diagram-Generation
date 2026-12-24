import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { queryKeys } from '@/shared/api/query-keys'
import { getJobDetail, listMyJobs, listMyProjectJobs, type JobSummary } from './api'

/** How often a job that is still queued or running is asked about again. */
export const ACTIVE_JOB_POLL_MS = 2000

export const isActive = (status: JobSummary['status']): boolean => status === 'queued' || status === 'running'

export function useMyProjectJobs(projectId: string, size: number) {
  return useQuery({
    queryKey: [...queryKeys.aiJobs(projectId), size],
    queryFn: () => listMyProjectJobs(projectId, size),
    // "Show more" keeps the shorter list on screen until the longer one has arrived.
    placeholderData: keepPreviousData,
    refetchInterval: (query) =>
      query.state.data?.items.some((job) => isActive(job.status)) ? ACTIVE_JOB_POLL_MS : false,
  })
}

/** The caller's jobs in every project, for the usage page. */
export function useMyJobs(size: number) {
  return useQuery({
    queryKey: [...queryKeys.myAiJobs, size],
    queryFn: () => listMyJobs(size),
    placeholderData: keepPreviousData,
    refetchInterval: (query) =>
      query.state.data?.items.some((job) => isActive(job.status)) ? ACTIVE_JOB_POLL_MS : false,
  })
}

export function useJobDetail(jobId: string) {
  return useQuery({
    queryKey: queryKeys.aiJob(jobId),
    queryFn: () => getJobDetail(jobId),
    // Steps arrive one model call at a time; once the job is over its record never changes again.
    refetchInterval: (query) => (query.state.data && isActive(query.state.data.status) ? ACTIVE_JOB_POLL_MS : false),
  })
}

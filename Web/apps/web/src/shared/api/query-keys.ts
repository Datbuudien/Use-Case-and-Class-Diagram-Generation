/** Every cache key in one place, so an invalidation after a mutation cannot miss a query by a typo. */
export const queryKeys = {
  session: ['session'] as const,
  projects: ['projects'] as const,
  project: (projectId: string) => ['projects', projectId] as const,
  snapshots: (projectId: string) => ['projects', projectId, 'snapshots'] as const,
  shareLinks: (projectId: string) => ['projects', projectId, 'share-links'] as const,
  /** The caller's own AI jobs in a project (the list query appends its page size). */
  aiJobs: (projectId: string) => ['projects', projectId, 'ai-jobs'] as const,
  aiJob: (jobId: string) => ['ai-jobs', jobId] as const,
}

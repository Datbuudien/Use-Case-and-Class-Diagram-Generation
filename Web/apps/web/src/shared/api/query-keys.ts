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
  /** The whole prompt of a job whose history entry is shortened. */
  aiJobPrompt: (jobId: string) => ['ai-jobs', jobId, 'prompt'] as const,
  /** The caller's own AI jobs in every project (the list query appends its page size). */
  myAiJobs: ['ai-jobs', 'mine'] as const,
  myUsage: (from: string, to: string) => ['stats', 'me', 'usage', from, to] as const,
  myQuota: ['stats', 'me', 'quota'] as const,
  adminOverview: (from: string, to: string) => ['stats', 'admin', 'overview', from, to] as const,
  /** The default limit and every override; a single user's quota hangs below it. */
  adminQuotas: ['stats', 'admin', 'quotas'] as const,
  adminUsersAll: ['stats', 'admin', 'users'] as const,
  adminUsers: (from: string, to: string, query: string, page: number) =>
    ['stats', 'admin', 'users', from, to, query, page] as const,
}

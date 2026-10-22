import { z } from 'zod'
import { ChangeSchema } from '@/features/collab'
import { getAccessToken, refreshAccessToken } from '@/shared/api/access-token'
import { api, jsonBody } from '@/shared/api/http'
import { ApiError, ProblemDetailSchema } from '@/shared/api/problem'

export type DiagramKind = 'usecase' | 'class'
export type { Change } from '@/features/collab'

export const JobErrorSchema = z.object({
  code: z.string(),
  message: z.string(),
  lintErrors: z.array(z.record(z.string(), z.unknown())).nullable().optional(),
})
export type JobError = z.infer<typeof JobErrorSchema>

export const JobSchema = z.object({
  id: z.string(),
  projectId: z.string(),
  task: z.enum(['generate', 'edit']),
  status: z.enum(['queued', 'running', 'succeeded', 'failed', 'cancelled']),
  stage: z.string(),
  snapshotId: z.string().nullable(),
  changeSet: z.array(ChangeSchema).nullable(),
  /** Mild lint errors the job was applied with. */
  warnings: z.array(z.unknown()).nullable().optional(),
  error: JobErrorSchema.nullable(),
})
export type Job = z.infer<typeof JobSchema>

/** Entries that do not parse (a newer kind of change, an unknown error shape) are left out, not fatal to the job. */
const tolerantArray = <T extends z.ZodType>(item: T) =>
  z.array(z.unknown()).transform((entries) => entries.flatMap((entry) => item.safeParse(entry).data ?? []))

/** A lint or output-gate error as uml_schema reports it: code, path, message. */
export const LintIssueSchema = z.object({ code: z.string(), path: z.string().catch(''), message: z.string().catch('') })
export type LintIssue = z.infer<typeof LintIssueSchema>

/** One model call of a job: first answer, re-ask after a refused output, or a repair round. */
export const JobStepSchema = z.object({
  seq: z.number(),
  step: z.enum(['usecase', 'class', 'edit']),
  /** 0 is the first answer; n ≥ 1 is repair round n. */
  attempt: z.number(),
  requestedModel: z.string().nullable(),
  model: z.string(),
  outcome: z.string().nullable(),
  errorCode: z.string().nullable(),
  tokensIn: z.number(),
  tokensOut: z.number(),
  latencyMs: z.number(),
  /** LiteLLM answered from a fallback model; null when the call failed before saying. */
  fallback: z.boolean().nullable(),
  lintErrors: tolerantArray(LintIssueSchema),
})
export type JobStep = z.infer<typeof JobStepSchema>

/** Everything the service keeps about one job of the caller, for the history details. */
export const JobDetailSchema = z.object({
  id: z.string(),
  projectId: z.string(),
  task: z.enum(['generate', 'edit']),
  status: z.enum(['queued', 'running', 'succeeded', 'failed', 'cancelled']),
  stage: z.string(),
  modelAlias: z.string(),
  changeSet: tolerantArray(ChangeSchema).nullable(),
  warnings: tolerantArray(LintIssueSchema).nullable(),
  error: JobErrorSchema.nullable(),
  steps: z.array(JobStepSchema),
  createdAt: z.string(),
  startedAt: z.string().nullable(),
  finishedAt: z.string().nullable(),
})
export type JobDetail = z.infer<typeof JobDetailSchema>

export const JobSummarySchema = z.object({
  id: z.string(),
  projectId: z.string(),
  task: z.enum(['generate', 'edit']),
  status: z.enum(['queued', 'running', 'succeeded', 'failed', 'cancelled']),
  stage: z.string(),
  /** First 120 characters of the stored (masked) prompt. */
  prompt: z.string(),
  createdAt: z.string(),
  finishedAt: z.string().nullable(),
})
export type JobSummary = z.infer<typeof JobSummarySchema>

const JobPageSchema = z.object({ items: z.array(JobSummarySchema), total: z.number() })
export type JobPage = z.infer<typeof JobPageSchema>

export type GenerateRequest = {
  projectId: string
  task: 'generate'
  prompt: string
  language: 'vi' | 'en'
  targets: DiagramKind[]
  /** Where each kind is written; a kind without one goes to the project's first diagram of that kind. */
  diagramIds?: Partial<Record<DiagramKind, string>>
}

export type EditRequest = { projectId: string; task: 'edit'; prompt: string; language: 'vi' | 'en'; diagramId: string }

const CreatedSchema = z.object({ jobId: z.string() })

/** Queues a job; progress follows on {@link streamJobEvents}. */
export const createJob = (request: GenerateRequest | EditRequest): Promise<string> =>
  api('/ai/jobs', CreatedSchema, jsonBody(request)).then((created) => created.jobId)

export const getJob = (jobId: string): Promise<Job> => api(`/ai/jobs/${jobId}`, JobSchema)

export const getJobDetail = (jobId: string): Promise<JobDetail> => api(`/ai/jobs/${jobId}`, JobDetailSchema)

/** The caller's own jobs in one project, newest first: other members' jobs are theirs to see. */
export const listMyProjectJobs = (projectId: string, size: number): Promise<JobPage> =>
  api(`/ai/jobs?${new URLSearchParams({ mine: 'true', projectId, size: String(size) }).toString()}`, JobPageSchema)

/** The caller's own jobs in every project, newest first. */
export const listMyJobs = (size: number): Promise<JobPage> =>
  api(`/ai/jobs?${new URLSearchParams({ mine: 'true', size: String(size) }).toString()}`, JobPageSchema)

export const cancelJob = (jobId: string): Promise<Job> => api(`/ai/jobs/${jobId}`, JobSchema, { method: 'DELETE' })

/**
 * The PlantUML text of one diagram of the project, rendered on the server by the dataset's own renderer. Not JSON,
 * so it bypasses {@link api}; the token and the single refresh retry are the same.
 */
export async function exportPlantUml(projectId: string, diagramId: string, retry = true): Promise<string> {
  const token = getAccessToken()
  const response = await fetch('/api/ai/export/plantuml', {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json', ...(token === null ? {} : { Authorization: `Bearer ${token}` }) },
    body: JSON.stringify({ projectId, diagramId }),
  })
  if (response.status === 401 && retry && (await refreshAccessToken()) !== null) {
    return exportPlantUml(projectId, diagramId, false)
  }
  if (!response.ok) {
    const problem = ProblemDetailSchema.safeParse(await response.json().catch(() => null))
    throw new ApiError(response.status, problem.success ? problem.data : null)
  }
  return response.text()
}

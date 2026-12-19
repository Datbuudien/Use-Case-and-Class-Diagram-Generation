import { z } from 'zod'
import { ChangeSchema } from '@/features/collab'
import { getAccessToken, refreshAccessToken } from '@/shared/api/access-token'
import { api, jsonBody } from '@/shared/api/http'
import { ApiError, ProblemDetailSchema } from '@/shared/api/problem'

export type DiagramKind = 'usecase' | 'class'
export type { Change } from '@/features/collab'

/** One step of an edit message the service split into steps: step `index` (from 1) of `total`. */
export const EditStepRefSchema = z.object({ index: z.number(), total: z.number(), text: z.string() })
export type EditStepRef = z.infer<typeof EditStepRefSchema>

/** A step of a split edit and what became of it; an unknown status reads as pending. */
export const EditStepSchema = z.object({
  index: z.number(),
  text: z.string(),
  status: z.enum(['pending', 'running', 'changed', 'unchanged', 'failed']).catch('pending'),
})
export type EditStep = z.infer<typeof EditStepSchema>

export const JobErrorSchema = z.object({
  code: z.string(),
  message: z.string(),
  lintErrors: z.array(z.record(z.string(), z.unknown())).nullable().optional(),
  /** A split edit that failed in this step; nothing was written. */
  step: EditStepRefSchema.optional(),
})
export type JobError = z.infer<typeof JobErrorSchema>

/** A diagram the proposal writes into: null diagramId when the apply would create it. */
export const ProposedDiagramSchema = z.object({ type: z.enum(['usecase', 'class']), diagramId: z.string().nullable() })

/** What a job asked with `review` would change, computed on a copy of the document; nothing is written yet. */
export const ProposalSchema = z.object({
  changeSet: z.array(ChangeSchema),
  diagrams: z.array(ProposedDiagramSchema),
  expiresAt: z.string(),
  /** An edit message split into steps: shown, numbered, above the change set. */
  editSteps: z.array(EditStepSchema).optional(),
})
export type Proposal = z.infer<typeof ProposalSchema>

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
  /** Present while the job waits for review. */
  proposal: ProposalSchema.nullable().optional(),
  /** The steps of an edit message the service split; null for a one-instruction edit. */
  editSteps: z.array(EditStepSchema).nullable().optional(),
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
  /** `edit_split`: the writer's call that split an edit message into steps. */
  step: z.enum(['usecase', 'class', 'edit', 'edit_split']),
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
  /** The stored prompt is longer than `prompt`; {@link getJobPrompt} reads all of it. */
  promptTruncated: z.boolean().optional(),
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
  /** Stop for review before anything is written (the panel always asks). */
  review?: boolean
}

export type EditRequest = {
  projectId: string
  task: 'edit'
  prompt: string
  language: 'vi' | 'en'
  diagramId: string
  review?: boolean
}

const CreatedSchema = z.object({ jobId: z.string() })

/** Queues a job; progress follows on {@link streamJobEvents}. */
export const createJob = (request: GenerateRequest | EditRequest): Promise<string> =>
  api('/ai/jobs', CreatedSchema, jsonBody(request)).then((created) => created.jobId)

export const getJob = (jobId: string): Promise<Job> => api(`/ai/jobs/${jobId}`, JobSchema)

export const getJobDetail = (jobId: string): Promise<JobDetail> => api(`/ai/jobs/${jobId}`, JobDetailSchema)

const JobPromptSchema = z.object({ prompt: z.string() })

/** The whole stored (masked) prompt of a job, which the history only lists shortened. */
export const getJobPrompt = (jobId: string): Promise<string> =>
  api(`/ai/jobs/${jobId}`, JobPromptSchema).then((job) => job.prompt)

/** The caller's own jobs in one project, newest first: other members' jobs are theirs to see. */
export const listMyProjectJobs = (projectId: string, size: number): Promise<JobPage> =>
  api(`/ai/jobs?${new URLSearchParams({ mine: 'true', projectId, size: String(size) }).toString()}`, JobPageSchema)

/** The caller's own jobs in every project, newest first. */
export const listMyJobs = (size: number): Promise<JobPage> =>
  api(`/ai/jobs?${new URLSearchParams({ mine: 'true', size: String(size) }).toString()}`, JobPageSchema)

export const cancelJob = (jobId: string): Promise<Job> => api(`/ai/jobs/${jobId}`, JobSchema, { method: 'DELETE' })

/**
 * Writes the proposal of a job waiting for review — every diagram, or only those named. Answers once it is written or
 * has failed; the progress stream tells the same. A proposal is discarded with {@link cancelJob}.
 */
export const approveJob = (jobId: string, diagrams?: DiagramKind[]): Promise<Job> =>
  api(`/ai/jobs/${jobId}/approve`, JobSchema, jsonBody(diagrams ? { diagrams } : {}))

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

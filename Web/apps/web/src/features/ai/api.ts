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
  error: JobErrorSchema.nullable(),
})
export type Job = z.infer<typeof JobSchema>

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

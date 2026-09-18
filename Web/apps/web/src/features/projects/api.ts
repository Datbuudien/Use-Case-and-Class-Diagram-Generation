import { z } from 'zod'
import { api } from '@/shared/api/http'

export const ProjectRoleSchema = z.enum(['owner', 'editor', 'viewer'])

export const ProjectSchema = z.object({
  id: z.string(),
  name: z.string(),
  ownerId: z.string(),
  visibility: z.enum(['private', 'link']),
  role: ProjectRoleSchema,
  createdAt: z.iso.datetime(),
  updatedAt: z.iso.datetime(),
})

export type Project = z.infer<typeof ProjectSchema>
export type ProjectRole = z.infer<typeof ProjectRoleSchema>

/** Projects the caller owns and projects shared with them, most recently changed first. */
export const listProjects = (): Promise<Project[]> => api('/projects', z.array(ProjectSchema))

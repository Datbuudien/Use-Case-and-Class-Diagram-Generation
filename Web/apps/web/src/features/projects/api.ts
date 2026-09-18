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

export const ProjectMemberSchema = z.object({
  userId: z.string(),
  role: ProjectRoleSchema,
  joinedAt: z.iso.datetime(),
})

export const ProjectDetailSchema = ProjectSchema.extend({ members: z.array(ProjectMemberSchema) })

/** Short-lived ticket for the collaboration socket; `role` is what the server will grant on that socket. */
export const CollabTokenSchema = z.object({
  token: z.string(),
  role: ProjectRoleSchema,
  expiresIn: z.number(),
})

export type Project = z.infer<typeof ProjectSchema>
export type ProjectDetail = z.infer<typeof ProjectDetailSchema>
export type ProjectRole = z.infer<typeof ProjectRoleSchema>
export type CollabToken = z.infer<typeof CollabTokenSchema>

/** Projects the caller owns and projects shared with them, most recently changed first. */
export const listProjects = (): Promise<Project[]> => api('/projects', z.array(ProjectSchema))

/** One project with its members; 404 when the caller is not a member. */
export const getProject = (projectId: string): Promise<ProjectDetail> =>
  api(`/projects/${projectId}`, ProjectDetailSchema)

/**
 * Mints a token for the collaboration socket. Called again on every (re)connect, so an expired ticket or a role
 * changed meanwhile is picked up without reloading the page.
 */
export const fetchCollabToken = (projectId: string): Promise<CollabToken> =>
  api(`/projects/${projectId}/collab-token`, CollabTokenSchema, { method: 'POST' })

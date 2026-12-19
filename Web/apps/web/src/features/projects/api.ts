import { z } from 'zod'
import { api, jsonBody } from '@/shared/api/http'

export const ProjectRoleSchema = z.enum(['owner', 'editor', 'viewer'])

/** A share link hands out one of these; ownership is never given away by a link. */
export const SharedRoleSchema = z.enum(['editor', 'viewer'])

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
  /** Null when the account no longer exists or the auth service could not be asked. */
  email: z.string().nullable().optional(),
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

export const ShareLinkSchema = z.object({
  id: z.string(),
  role: SharedRoleSchema,
  expiresAt: z.iso.datetime(),
  revokedAt: z.iso.datetime().nullable(),
  /** Decided by the server against its own clock, so a wrong clock in the browser cannot show a dead link as live. */
  active: z.boolean(),
  createdAt: z.iso.datetime(),
})

/** The answer to creating a link, and the only place the raw token ever appears. */
export const CreatedShareLinkSchema = z.object({
  id: z.string(),
  token: z.string(),
  role: SharedRoleSchema,
  expiresAt: z.iso.datetime(),
})

export const RedeemedShareSchema = z.object({
  projectId: z.string(),
  projectName: z.string(),
  role: ProjectRoleSchema,
})

export type Project = z.infer<typeof ProjectSchema>
export type ProjectDetail = z.infer<typeof ProjectDetailSchema>
export type ProjectMember = z.infer<typeof ProjectMemberSchema>
export type ProjectRole = z.infer<typeof ProjectRoleSchema>
export type SharedRole = z.infer<typeof SharedRoleSchema>
export type CollabToken = z.infer<typeof CollabTokenSchema>
export type ShareLink = z.infer<typeof ShareLinkSchema>
export type CreatedShareLink = z.infer<typeof CreatedShareLinkSchema>
export type RedeemedShare = z.infer<typeof RedeemedShareSchema>

/** Same limit as the column behind it: a name refused here never reaches the server. */
export const PROJECT_NAME_MAX_LENGTH = 120

/** Projects the caller owns and projects shared with them, most recently changed first. */
export const listProjects = (): Promise<Project[]> => api('/projects', z.array(ProjectSchema))

/** One project with its members; 404 when the caller is not a member. */
export const getProject = (projectId: string): Promise<ProjectDetail> =>
  api(`/projects/${projectId}`, ProjectDetailSchema)

/** The caller becomes the owner of what they create. */
export const createProject = (name: string): Promise<Project> => api('/projects', ProjectSchema, jsonBody({ name }))

export const renameProject = (projectId: string, name: string): Promise<Project> =>
  api(`/projects/${projectId}`, ProjectSchema, { method: 'PATCH', body: JSON.stringify({ name }) })

/** Owner only. The project is soft-deleted server side; the document and its snapshots follow through an event. */
export const deleteProject = (projectId: string): Promise<void> =>
  api(`/projects/${projectId}`, z.undefined(), { method: 'DELETE' })

/**
 * Mints a token for the collaboration socket. Called again on every (re)connect, so an expired ticket or a role
 * changed meanwhile is picked up without reloading the page.
 */
export const fetchCollabToken = (projectId: string): Promise<CollabToken> =>
  api(`/projects/${projectId}/collab-token`, CollabTokenSchema, { method: 'POST' })

/** Owner only, and without their tokens: those are hashed in the database and cannot be shown again. */
export const listShareLinks = (projectId: string): Promise<ShareLink[]> =>
  api(`/projects/${projectId}/share-links`, z.array(ShareLinkSchema))

export const createShareLink = (
  projectId: string,
  role: SharedRole,
  expiresInDays: number,
): Promise<CreatedShareLink> =>
  api(`/projects/${projectId}/share-links`, CreatedShareLinkSchema, jsonBody({ role, expiresInDays }))

export const revokeShareLink = (projectId: string, linkId: string): Promise<void> =>
  api(`/projects/${projectId}/share-links/${linkId}`, z.undefined(), { method: 'DELETE' })

/** Owner only. Lowering somebody's role also closes the sockets they have open. */
export const changeMemberRole = (projectId: string, userId: string, role: ProjectRole): Promise<ProjectMember> =>
  api(`/projects/${projectId}/members/${userId}`, ProjectMemberSchema, {
    method: 'PATCH',
    body: JSON.stringify({ role }),
  })

/** An owner removes anybody; everyone else may pass their own id, which is how a member leaves a project. */
export const removeMember = (projectId: string, userId: string): Promise<void> =>
  api(`/projects/${projectId}/members/${userId}`, z.undefined(), { method: 'DELETE' })

/**
 * Accepts an invitation. A wrong, expired or revoked token all answer 404 on purpose, so this call cannot be used
 * to find out whether a link ever existed. Redeeming never lowers a role the caller already has.
 */
export const redeemShare = (token: string): Promise<RedeemedShare> =>
  api(`/share/${encodeURIComponent(token)}/redeem`, RedeemedShareSchema, { method: 'POST' })

/** The address written on an invitation: this app's own origin, so it works in dev and behind the gateway alike. */
export const shareUrl = (token: string): string => `${window.location.origin}/share/${token}`

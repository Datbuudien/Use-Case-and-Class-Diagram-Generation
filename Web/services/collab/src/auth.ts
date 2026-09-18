import { createRemoteJWKSet, jwtVerify, type JWTPayload } from 'jose'
import type { Config } from './config'

export type ProjectRole = 'owner' | 'editor' | 'viewer'

/** What the server knows about a connection once its token has been verified. */
export type CollabContext = { userId: string; projectId: string; role: ProjectRole }

export class TokenRejected extends Error {
  constructor(reason: string) {
    super(reason)
    this.name = 'TokenRejected'
  }
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

export const isProjectId = (value: string): boolean => UUID.test(value)

const isRole = (value: unknown): value is ProjectRole => value === 'owner' || value === 'editor' || value === 'viewer'

export type VerifyCollabToken = (token: string, documentName: string) => Promise<CollabContext>

/**
 * Verifies the short-lived ticket the web app was given for one project.
 *
 * <p>The audience check is what keeps the two kinds of token apart: an access token for the REST API is signed by the
 * same service with the same key, and without it anyone signed in could open any socket. The `pid` check is what
 * keeps a ticket for one project from opening another.
 */
export function createTokenVerifier(config: Config): VerifyCollabToken {
  const keys = createRemoteJWKSet(new URL(config.JWKS_URL))

  return async (token, documentName) => {
    if (!isProjectId(documentName)) throw new TokenRejected('document name is not a project id')
    if (!token) throw new TokenRejected('no token')

    let payload: JWTPayload
    try {
      ;({ payload } = await jwtVerify(token, keys, {
        issuer: config.JWT_ISSUER,
        audience: config.COLLAB_AUDIENCE,
        algorithms: ['RS256'],
      }))
    } catch (error) {
      // The reason travels no further than the log: a caller learns only that the token was refused.
      throw new TokenRejected(error instanceof Error ? error.message : 'token could not be verified')
    }

    const { sub, pid, role } = payload
    if (typeof sub !== 'string' || !isProjectId(sub)) throw new TokenRejected('token has no usable subject')
    if (pid !== documentName) throw new TokenRejected('token was issued for another project')
    if (!isRole(role)) throw new TokenRejected('token has no usable role')

    return { userId: sub, projectId: documentName, role }
  }
}

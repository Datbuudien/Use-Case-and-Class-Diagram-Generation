import { randomUUID } from 'node:crypto'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import { FakeAuthServer } from '../test/support/fake-auth'
import { createTokenVerifier, isProjectId, type VerifyCollabToken } from './auth'
import { loadConfig } from './config'

let auth: FakeAuthServer
let verify: VerifyCollabToken

const projectId = randomUUID()

beforeAll(async () => {
  auth = await FakeAuthServer.start()
  verify = createTokenVerifier(
    loadConfig({
      DATABASE_URL: 'postgres://unused',
      JWKS_URL: auth.jwksUrl,
      INTERNAL_TOKEN: 'internal-token-for-tests-0123456789',
    } as NodeJS.ProcessEnv),
  )
})

afterAll(async () => auth.stop())

describe('a collaboration token', () => {
  it('names the user, the project and what they may do', async () => {
    const userId = randomUUID()
    const token = await auth.token({ projectId, userId, role: 'viewer' })

    await expect(verify(token, projectId)).resolves.toEqual({ userId, projectId, role: 'viewer' })
  })

  /** An access token for the REST API is signed by the same service with the same key; only the audience differs. */
  it('is refused when it was meant for the REST API', async () => {
    const token = await auth.token({ projectId, audience: 'uml-api' })

    await expect(verify(token, projectId)).rejects.toThrow()
  })

  it('is refused when somebody else signed it', async () => {
    const token = await auth.token({ projectId, issuer: 'not-our-auth' })

    await expect(verify(token, projectId)).rejects.toThrow()
  })

  /** Without this, a ticket for a project the user may open would open every other project too. */
  it('is refused for a document it was not issued for', async () => {
    const token = await auth.token({ projectId })

    await expect(verify(token, randomUUID())).rejects.toThrow('issued for another project')
  })

  it('is refused once it has expired', async () => {
    const token = await auth.expiredToken(projectId)

    await expect(verify(token, projectId)).rejects.toThrow()
  })

  it('is refused when it carries no usable role', async () => {
    const token = await auth.token({ projectId, role: 'admin' as 'owner' })

    await expect(verify(token, projectId)).rejects.toThrow('no usable role')
  })

  it('is refused when there is none', async () => {
    await expect(verify('', projectId)).rejects.toThrow('no token')
  })

  /** Document names come from the socket, so a made-up one must not create a document. */
  it('is refused for a document name that is not a project id', async () => {
    const token = await auth.token({ projectId })

    await expect(verify(token, 'not-a-uuid')).rejects.toThrow('not a project id')
  })
})

describe('isProjectId', () => {
  it('accepts a uuid and nothing else', () => {
    expect(isProjectId(randomUUID())).toBe(true)
    expect(isProjectId('../etc/passwd')).toBe(false)
    expect(isProjectId('')).toBe(false)
  })
})

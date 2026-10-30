import { describe, expect, it } from 'vitest'
import { messages } from '@/messages/vi'
import { errorMessage } from './error-message'
import { ApiError } from './problem'

const problem = (status: number, code: string) =>
  new ApiError(status, { type: `https://uml-collab.local/problems/${code}`, status })

describe('errorMessage', () => {
  it('uses the sentence of the problem code', () => {
    expect(errorMessage(problem(401, 'invalid-credentials'))).toBe(messages.errors['invalid-credentials'])
    expect(errorMessage(problem(503, 'service-unavailable'))).toBe(messages.errors['service-unavailable'])
  })

  /** What the dev proxy answers while the gateway is down: a bare 500/502 with no problem document. */
  it('says the server cannot be reached when a server error carries no problem document', () => {
    expect(errorMessage(new ApiError(500, null))).toBe(messages.errors.serverUnreachable)
    expect(errorMessage(new ApiError(502, null))).toBe(messages.errors.serverUnreachable)
  })

  it('keeps the neutral sentence for an unknown client error and the network one for a failed fetch', () => {
    expect(errorMessage(new ApiError(418, null))).toBe(messages.errors.unknown)
    expect(errorMessage(new TypeError('Failed to fetch'))).toBe(messages.errors.network)
  })
})

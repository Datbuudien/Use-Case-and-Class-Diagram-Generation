import { afterEach, describe, expect, it, vi } from 'vitest'
import { fakeApi, json, problem } from '@/test/fake-api'
import { ApiError } from '@/shared/api/problem'
import { createTokenSource } from './token-source'

afterEach(() => vi.unstubAllGlobals())

const TICKET = 'POST /api/projects/p-1/collab-token'

describe('createTokenSource', () => {
  it('asks the project service through the gateway and hands the token to the provider', async () => {
    const api = fakeApi({ [TICKET]: () => json({ token: 'jwt-1', role: 'owner', expiresIn: 300 }) })
    const source = createTokenSource('p-1')

    await expect(source.token()).resolves.toBe('jwt-1')
    expect(api.calledWith(TICKET)).toBe(1)
  })

  it('assumes the least until the first ticket has arrived', () => {
    expect(createTokenSource('p-1').lastRole()).toBe('viewer')
  })

  it('remembers the role of the last ticket, so a reconnect picks up a downgrade', async () => {
    let role = 'editor'
    fakeApi({ [TICKET]: () => json({ token: 'jwt', role, expiresIn: 300 }) })
    const source = createTokenSource('p-1')

    await source.token()
    expect(source.lastRole()).toBe('editor')

    role = 'viewer'
    await source.token()
    expect(source.lastRole()).toBe('viewer')
  })

  it('lets a refused ticket through to the provider, which reports it as an authentication failure', async () => {
    fakeApi({ [TICKET]: () => problem(404, 'not-found') })
    await expect(createTokenSource('p-1').token()).rejects.toBeInstanceOf(ApiError)
  })
})

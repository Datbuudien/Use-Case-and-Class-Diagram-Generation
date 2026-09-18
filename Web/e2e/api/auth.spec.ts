import { expect, test } from '@playwright/test'
import { bearer, newContext, postAuth, refreshCookie, registerAccount, signIn } from './support/platform'

test.describe('accounts and sessions through the gateway', () => {
  test('registers, signs in and recognises the account', async () => {
    const account = await registerAccount('Nguyễn Đức Đạt')

    const accessToken = await signIn(account.api, account.email)
    const me = await account.api.get('/api/auth/me', { headers: bearer(accessToken) })

    expect(me.status()).toBe(200)
    // The display name goes through the gateway and two services without losing its diacritics.
    expect(await me.json()).toMatchObject({ id: account.id, email: account.email, displayName: 'Nguyễn Đức Đạt' })
    await account.api.dispose()
  })

  test('refuses a caller with no token at all', async () => {
    const anonymous = await newContext()

    const response = await anonymous.get('/api/projects')

    expect(response.status()).toBe(401)
    expect(await response.json()).toMatchObject({ type: expect.stringContaining('unauthorized') })
    await anonymous.dispose()
  })

  test('rotates the refresh token on every use', async () => {
    const account = await registerAccount('Xoay vòng')
    const first = await refreshCookie(account.api)

    const refreshed = await postAuth(account.api, '/api/auth/refresh')
    expect(refreshed.status()).toBe(200)

    const second = await refreshCookie(account.api)
    expect(second).not.toBe(first)
    // The token that came back works, which is what keeps a reloaded page signed in.
    const me = await account.api.get('/api/auth/me', {
      headers: bearer(((await refreshed.json()) as { accessToken: string }).accessToken),
    })
    expect(me.status()).toBe(200)
    await account.api.dispose()
  })

  /**
   * A refresh token that turns up twice is either a copy in somebody else's hands or a replay. The auth service
   * cannot tell which, so it revokes the whole family — this account is signed out everywhere, on purpose.
   */
  test('treats a reused refresh token as theft and ends the session', async () => {
    const account = await registerAccount('Bị đánh cắp')
    const stolen = await refreshCookie(account.api)
    expect((await postAuth(account.api, '/api/auth/refresh')).status()).toBe(200)

    // A second browser replaying the token it captured before the rotation.
    const thief = await newContext()
    await thief.storageState()
    const replay = await postAuth(thief, '/api/auth/refresh', { headers: { Cookie: `refresh_token=${stolen}` } })

    expect(replay.status()).toBe(401)
    // The legitimate session is gone too: the whole family was revoked.
    expect((await postAuth(account.api, '/api/auth/refresh')).status()).toBe(401)
    await Promise.all([account.api.dispose(), thief.dispose()])
  })

  test('signs out and leaves the refresh token unusable', async () => {
    const account = await registerAccount('Đăng xuất')

    expect((await postAuth(account.api, '/api/auth/logout')).status()).toBe(204)

    expect((await postAuth(account.api, '/api/auth/refresh')).status()).toBe(401)
    await account.api.dispose()
  })
})

import { z } from 'zod'

const AccessTokenResponse = z.object({ accessToken: z.string(), expiresIn: z.number() })

/**
 * The access token lives in memory only. Putting it in localStorage would hand it to any script that manages to run
 * on the page; the session itself survives a reload through the httpOnly refresh cookie instead.
 */
let accessToken: string | null = null

/** The refresh in flight, if any. See {@link refreshAccessToken}. */
let refreshing: Promise<string | null> | null = null

export const getAccessToken = (): string | null => accessToken

export const setAccessToken = (token: string | null): void => {
  accessToken = token
}

/**
 * Asks for a new access token with the refresh cookie.
 *
 * <p>Every caller waits on the same request. Refresh tokens rotate, and the auth service treats a second use of the
 * same token as theft and revokes the whole family — so two refreshes racing each other would not just waste a call,
 * they would sign the user out.
 */
export function refreshAccessToken(): Promise<string | null> {
  refreshing ??= fetch('/api/auth/refresh', { method: 'POST', credentials: 'include' })
    .then(async (response) => (response.ok ? AccessTokenResponse.parse(await response.json()).accessToken : null))
    .catch(() => null)
    .then((token) => {
      setAccessToken(token)
      return token
    })
    .finally(() => {
      refreshing = null
    })
  return refreshing
}

/** Test seam: forgets the token and any refresh in flight. */
export function resetAccessTokenForTests(): void {
  accessToken = null
  refreshing = null
}

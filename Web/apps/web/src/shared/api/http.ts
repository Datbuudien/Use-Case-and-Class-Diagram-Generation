import type { z } from 'zod'
import { getAccessToken, refreshAccessToken } from './access-token'
import { ApiError, ProblemDetailSchema, type ProblemDetail } from './problem'

/** Everything goes through the gateway on this origin; the dev server proxies it (see vite.config.ts). */
const BASE_PATH = '/api'

/**
 * One call to the platform API: attaches the access token, validates the answer, and turns a failure into an
 * {@link ApiError} carrying the problem document.
 *
 * <p>A 401 is retried exactly once, after a refresh. A second 401 means the session is really gone: retrying again
 * would loop against the gateway and, because refresh tokens rotate, could revoke a session that was still good.
 */
export async function api<T>(
  path: string,
  schema: z.ZodType<T>,
  init: RequestInit = {},
  retryAfterRefresh = true,
): Promise<T> {
  const token = getAccessToken()
  const response = await fetch(`${BASE_PATH}${path}`, {
    ...init,
    credentials: 'include',
    headers: {
      ...(init.body === undefined ? {} : { 'Content-Type': 'application/json' }),
      ...(token === null ? {} : { Authorization: `Bearer ${token}` }),
      ...init.headers,
    },
  })

  if (response.status === 401 && retryAfterRefresh) {
    const refreshed = await refreshAccessToken()
    if (refreshed !== null) return api(path, schema, init, false)
  }

  if (!response.ok) throw new ApiError(response.status, await problemOf(response))
  if (response.status === 204) return schema.parse(undefined)
  return schema.parse(await response.json())
}

export const jsonBody = (value: unknown): RequestInit => ({ method: 'POST', body: JSON.stringify(value) })

async function problemOf(response: Response): Promise<ProblemDetail | null> {
  try {
    return ProblemDetailSchema.parse(await response.json())
  } catch {
    // A proxy or a crash can answer with something that is not a problem document; the status still stands.
    return null
  }
}

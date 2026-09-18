import { z } from 'zod'
import { getAccessToken, refreshAccessToken, setAccessToken } from '@/shared/api/access-token'
import { api, jsonBody } from '@/shared/api/http'

export const UserSchema = z.object({
  id: z.string(),
  email: z.string(),
  displayName: z.string(),
  roles: z.array(z.string()),
})

export type User = z.infer<typeof UserSchema>

const SignedInSchema = z.object({ accessToken: z.string(), expiresIn: z.number(), user: UserSchema })

export type Credentials = { email: string; password: string }
export type Registration = Credentials & { displayName: string }

/** Creating the account does not start a session — the sign-in that follows does, so the new user lands signed in. */
export async function register(registration: Registration): Promise<User> {
  await api('/auth/register', UserSchema, jsonBody(registration))
  return login({ email: registration.email, password: registration.password })
}

export async function login(credentials: Credentials): Promise<User> {
  return keepSession(await api('/auth/login', SignedInSchema, jsonBody(credentials)))
}

export async function logout(): Promise<void> {
  try {
    await api('/auth/logout', z.undefined(), { method: 'POST' })
  } finally {
    // Whatever the server said, this browser is done with the session.
    setAccessToken(null)
  }
}

/**
 * Who is signed in, or null. On a fresh page the access token is gone but the refresh cookie is not, so one refresh
 * decides whether the visitor is still signed in — this is what makes a reload keep the session.
 */
export async function loadSession(): Promise<User | null> {
  const token = getAccessToken() ?? (await refreshAccessToken())
  if (token === null) return null
  return api('/auth/me', UserSchema)
}

function keepSession(response: z.infer<typeof SignedInSchema>): User {
  setAccessToken(response.accessToken)
  return response.user
}

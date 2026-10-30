import { messages } from '@/messages/vi'
import { ApiError } from './problem'

const known = messages.errors as Record<string, string | undefined>

/**
 * A sentence to show the user for a failed call. The problem code of the platform decides it; anything unknown falls
 * back to a neutral sentence rather than leaking a server message into the interface.
 *
 * <p>A server error with no problem document did not come from a service of the platform: it is the dev proxy or a
 * load balancer saying the gateway cannot be reached (the stack is down or still starting), which deserves a sentence
 * that says so rather than "something went wrong".
 */
export function errorMessage(error: unknown): string {
  if (!(error instanceof ApiError)) return messages.errors.network
  if (error.problem === null && error.status >= 500) return messages.errors.serverUnreachable
  return known[error.code ?? ''] ?? known[String(error.status)] ?? messages.errors.unknown
}

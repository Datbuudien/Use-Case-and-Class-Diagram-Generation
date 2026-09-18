import { messages } from '@/messages/vi'
import { ApiError } from './problem'

const known = messages.errors as Record<string, string | undefined>

/**
 * A sentence to show the user for a failed call. The problem code of the platform decides it; anything unknown falls
 * back to a neutral sentence rather than leaking a server message into the interface.
 */
export function errorMessage(error: unknown): string {
  if (!(error instanceof ApiError)) return messages.errors.network
  return known[error.code ?? ''] ?? known[String(error.status)] ?? messages.errors.unknown
}

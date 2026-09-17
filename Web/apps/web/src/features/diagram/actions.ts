import { DiagramError } from '@uml/diagram-core'
import { toast } from 'sonner'
import { messages } from '@/messages/vi'

export const errorMessage = (error: unknown): string =>
  error instanceof DiagramError ? messages.errors[error.code] : messages.app.unexpectedError

/**
 * Runs a document command from the UI. A rejected command (DiagramError) has written nothing: it is reported to the
 * user and `undefined` is returned. Unexpected errors are reported and logged, never swallowed silently.
 */
export function runAction<T>(action: () => T): T | undefined {
  try {
    return action()
  } catch (error) {
    toast.error(errorMessage(error))
    if (!(error instanceof DiagramError)) console.error(error)
    return undefined
  }
}

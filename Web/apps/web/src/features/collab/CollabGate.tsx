import { Loader2 } from 'lucide-react'
import { Link } from 'react-router'
import { messages } from '@/messages/vi'
import { Button } from '@/shared/ui/button'
import { useCollab } from './use-collab'

function OpeningDocument({ detail }: { detail: string }) {
  return (
    <main
      className="text-muted-foreground flex min-h-svh flex-col items-center justify-center gap-2 p-6 text-sm"
      data-testid="collab-opening"
    >
      <p className="flex items-center gap-2" aria-busy="true">
        <Loader2 className="size-4 animate-spin" aria-hidden />
        {messages.collab.opening}
      </p>
      <p className="text-xs">{detail}</p>
    </main>
  )
}

export function CollabProblem({ message }: { message: string }) {
  return (
    <main className="flex min-h-svh flex-col items-center justify-center gap-4 p-6" role="alert">
      <p className="text-destructive text-sm">{message}</p>
      <Button asChild variant="outline" size="sm">
        <Link to="/">{messages.collab.backToProjects}</Link>
      </Button>
    </main>
  )
}

/**
 * Holds the editor back until the document has arrived. Nothing may be written before that: an element added to a
 * document that is still empty would be merged in next to the real content, and the project would open with two of
 * everything.
 *
 * <p>Losing the connection later does not close the editor — the changes made meanwhile are kept and sent on
 * reconnect, which is the whole point of editing on a CRDT. That state is shown by the banner inside the editor,
 * not here.
 */
export function CollabGate({ children }: { children: React.ReactNode }) {
  const { synced, status, authError } = useCollab()

  if (authError !== null) return <CollabProblem message={messages.collab.accessDenied} />
  if (!synced) {
    return (
      <OpeningDocument detail={status === 'disconnected' ? messages.collab.reconnecting : messages.collab.connecting} />
    )
  }
  return children
}

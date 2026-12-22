import { Link } from 'react-router'
import { messages } from '@/messages'
import { BrandLogo } from '@/shared/ui/brand-mark'
import { Button } from '@/shared/ui/button'
import { ErrorState } from '@/shared/ui/state-view'
import { Spinner } from '@/shared/ui/spinner'
import { useCollab } from './use-collab'

function OpeningDocument({ detail }: { detail: string }) {
  return (
    <main
      className="text-muted-foreground flex min-h-svh flex-col items-center justify-center gap-4 p-6 text-sm"
      data-testid="collab-opening"
    >
      <BrandLogo className="size-10" />
      <div role="status" className="grid justify-items-center gap-1">
        <p className="text-foreground flex items-center gap-2 font-medium" aria-busy="true">
          <Spinner className="size-4" />
          {messages.collab.opening}
        </p>
        <p className="text-xs">{detail}</p>
      </div>
    </main>
  )
}

export function CollabProblem({ message }: { message: string }) {
  return (
    <main className="flex min-h-svh flex-col items-center justify-center gap-1 p-6">
      <ErrorState compact title={messages.collab.openFailed} description={message} />
      <Button asChild variant="outline">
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

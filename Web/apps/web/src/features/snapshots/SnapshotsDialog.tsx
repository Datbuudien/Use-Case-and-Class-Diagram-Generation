import { History, RotateCcw, Save } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { useSession } from '@/features/auth'
import { useCollab } from '@/features/collab'
import { messages } from '@/messages/vi'
import { errorMessage } from '@/shared/api/error-message'
import { formatDateTime } from '@/shared/lib/format-date'
import { Button } from '@/shared/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from '@/shared/ui/dialog'
import type { Snapshot } from './api'
import { useCreateSnapshot, useRestoreSnapshot, useSnapshots } from './queries'

/**
 * Saved states of the project and the way back to one (F12). The snapshots live with the document in the
 * collaboration service, and a restore is written onto the live document there — so nothing is applied in this tab:
 * the rollback arrives through the same channel as anybody else's edit, for everyone who has the project open.
 */
export function SnapshotsDialog({ projectId }: { projectId: string }) {
  const [open, setOpen] = useState(false)
  const { role } = useCollab()
  const canEdit = role !== 'viewer'
  const snapshots = useSnapshots(projectId, open)
  const create = useCreateSnapshot(projectId)
  const restore = useRestoreSnapshot(projectId)
  const [confirming, setConfirming] = useState<string | null>(null)
  const session = useSession()
  const busy = create.isPending || restore.isPending

  const takeSnapshot = () =>
    create.mutate(undefined, {
      onSuccess: () => toast.success(messages.snapshots.created),
      onError: (error) => toast.error(errorMessage(error)),
    })

  const rollBack = (snapshotId: string) =>
    restore.mutate(snapshotId, {
      onSuccess: () => {
        setConfirming(null)
        toast.success(messages.snapshots.restored)
      },
      onError: (error) => toast.error(errorMessage(error)),
    })

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next)
        setConfirming(null)
      }}
    >
      <DialogTrigger asChild>
        <Button variant="outline" size="sm" data-testid="snapshots-open">
          <History /> {messages.snapshots.menu}
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>{messages.snapshots.title}</DialogTitle>
          <DialogDescription>
            {canEdit ? messages.snapshots.description : messages.snapshots.viewerHint}
          </DialogDescription>
        </DialogHeader>

        <div className="flex justify-end">
          <Button size="sm" disabled={!canEdit || busy} data-testid="snapshot-create" onClick={takeSnapshot}>
            <Save /> {create.isPending ? messages.snapshots.creating : messages.snapshots.create}
          </Button>
        </div>

        {snapshots.isPending && <p className="text-muted-foreground text-sm">{messages.app.loading}</p>}
        {snapshots.isError && (
          <p role="alert" className="text-destructive text-sm">
            {messages.snapshots.loadFailed}
          </p>
        )}
        {snapshots.data?.length === 0 && <p className="text-muted-foreground text-sm">{messages.snapshots.empty}</p>}
        {snapshots.data && snapshots.data.length > 0 && (
          <ul className="max-h-80 overflow-y-auto" data-testid="snapshot-list">
            {snapshots.data.map((snapshot) => (
              <SnapshotRow
                key={snapshot.id}
                snapshot={snapshot}
                mine={snapshot.createdBy !== null && snapshot.createdBy === session.data?.id}
                canEdit={canEdit}
                busy={busy}
                confirming={confirming === snapshot.id}
                onAsk={() => setConfirming(snapshot.id)}
                onCancel={() => setConfirming(null)}
                onConfirm={() => rollBack(snapshot.id)}
              />
            ))}
          </ul>
        )}
      </DialogContent>
    </Dialog>
  )
}

type SnapshotRowProps = {
  snapshot: Snapshot
  /** Whether the signed-in account took it; nobody else's name is known here, only their account id. */
  mine: boolean
  canEdit: boolean
  busy: boolean
  confirming: boolean
  onAsk: () => void
  onCancel: () => void
  onConfirm: () => void
}

function SnapshotRow({ snapshot, mine, canEdit, busy, confirming, onAsk, onCancel, onConfirm }: SnapshotRowProps) {
  const when = formatDateTime(snapshot.createdAt)

  return (
    <li className="flex flex-wrap items-center justify-between gap-2 border-t py-2 text-sm" data-testid="snapshot-row">
      <div className="min-w-0">
        <p className="font-medium">
          {when} · {messages.snapshots.reasons[snapshot.reason]}
          {mine && <span className="text-muted-foreground font-normal"> · {messages.snapshots.byYou}</span>}
        </p>
        <p className="text-muted-foreground truncate text-xs">
          {snapshot.diagrams.map((diagram) => diagram.name).join(' · ')}
        </p>
      </div>
      {confirming ? (
        <div className="flex items-center gap-2">
          <span className="text-xs">{messages.snapshots.confirm(when)}</span>
          <Button size="sm" variant="destructive" disabled={busy} data-testid="snapshot-confirm" onClick={onConfirm}>
            {busy ? messages.snapshots.restoring : messages.snapshots.restore}
          </Button>
          <Button size="sm" variant="ghost" disabled={busy} onClick={onCancel}>
            {messages.snapshots.cancel}
          </Button>
        </div>
      ) : (
        <Button
          size="sm"
          variant="outline"
          disabled={!canEdit || busy}
          title={canEdit ? undefined : messages.snapshots.viewerHint}
          data-testid="snapshot-restore"
          onClick={onAsk}
        >
          <RotateCcw /> {messages.snapshots.restore}
        </Button>
      )}
    </li>
  )
}

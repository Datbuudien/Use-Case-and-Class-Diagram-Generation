import { History, Save } from 'lucide-react'
import { useMemo, useState } from 'react'
import { toast } from 'sonner'
import { useSession } from '@/features/auth'
import { useMemberEmails } from '@/features/projects'
import { useCollab } from '@/features/collab'
import { messages } from '@/messages'
import { errorMessage } from '@/shared/api/error-message'
import { Button } from '@/shared/ui/button'
import { Hint } from '@/shared/ui/hint'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from '@/shared/ui/dialog'
import { EmptyState, ErrorState, LoadingState } from '@/shared/ui/state-view'
import type { Snapshot, SnapshotText } from './api'
import { useRestoreSnapshot, useSaveSnapshot, useSnapshots, type SaveRequest } from './queries'
import { RestoreChoiceForm } from './RestoreChoice'
import { SaveSnapshotForm } from './SaveSnapshotForm'
import { snapshotName } from './snapshot-name'
import { buildSnapshotTree, latestManual, savedByPeople } from './snapshot-tree'
import { SnapshotPreview } from './SnapshotPreview'
import { SnapshotTree } from './SnapshotTree'

/** What the dialog shows: the tree with a preview, the save form, or the question asked before a restore. */
type View = { kind: 'tree' } | { kind: 'save' } | { kind: 'restore'; snapshot: Snapshot }

/**
 * Saved states of the project and the way back to one (F12), drawn as the tree they form. The snapshots live with
 * the document in the collaboration service, and a restore is written onto the live document there — so nothing is
 * applied in this tab: the rollback arrives through the same channel as anybody else's edit, for everyone who has
 * the project open.
 */
export function SnapshotsDialog({ projectId }: { projectId: string }) {
  const [open, setOpen] = useState(false)
  const [view, setView] = useState<View>({ kind: 'tree' })
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const { role } = useCollab()
  const canEdit = role !== 'viewer'
  const snapshots = useSnapshots(projectId, open)
  const save = useSaveSnapshot(projectId)
  const restore = useRestoreSnapshot(projectId)
  const session = useSession()
  const myId = session.data?.id
  const emails = useMemberEmails(projectId)
  const busy = save.isPending || restore.isPending

  // Only what people saved: the snapshots taken before each AI run stay with the AI panel's undo.
  const shown = useMemo(() => (snapshots.data ? savedByPeople(snapshots.data) : undefined), [snapshots.data])
  const tree = useMemo(() => buildSnapshotTree(shown ?? []), [shown])
  const latest = useMemo(() => latestManual(shown ?? []), [shown])
  const selected = shown?.find((snapshot) => snapshot.id === selectedId)

  const saveNow = (request: SaveRequest) =>
    save.mutate(request, {
      onSuccess: (taken) => {
        toast.success(request.overwrite === null ? messages.snapshots.created : messages.snapshots.overwritten)
        setSelectedId(taken.id)
        setView({ kind: 'tree' })
      },
      onError: (error) => toast.error(errorMessage(error)),
    })

  const rollBack = (snapshot: Snapshot, kept: SnapshotText | null) =>
    restore.mutate(
      { snapshotId: snapshot.id, save: kept },
      {
        onSuccess: () => {
          toast.success(kept === null ? messages.snapshots.restored : messages.snapshots.restoredSaved)
          setView({ kind: 'tree' })
        },
        onError: (error) => toast.error(errorMessage(error)),
      },
    )

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (busy) return
        setOpen(next)
        setView({ kind: 'tree' })
      }}
    >
      <Hint label={messages.snapshots.menu}>
        <DialogTrigger asChild>
          <Button variant="ghost" size="icon-sm" aria-label={messages.snapshots.menu} data-testid="snapshots-open">
            <History />
          </Button>
        </DialogTrigger>
      </Hint>
      <DialogContent className="sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>
            {view.kind === 'save'
              ? messages.snapshots.saveTitle
              : view.kind === 'restore'
                ? messages.snapshots.restoreTitle(snapshotName(view.snapshot))
                : messages.snapshots.title}
          </DialogTitle>
          <DialogDescription>
            {view.kind === 'restore'
              ? messages.snapshots.restoreEveryone
              : canEdit
                ? messages.snapshots.description
                : messages.snapshots.viewerHint}
          </DialogDescription>
        </DialogHeader>

        {view.kind === 'save' && (
          <SaveSnapshotForm
            latest={latest}
            busy={save.isPending}
            onSubmit={saveNow}
            onCancel={() => setView({ kind: 'tree' })}
          />
        )}

        {view.kind === 'restore' && (
          <RestoreChoiceForm
            busy={restore.isPending}
            onChoose={(kept) => rollBack(view.snapshot, kept)}
            onCancel={() => setView({ kind: 'tree' })}
          />
        )}

        {view.kind === 'tree' && (
          <>
            <div className="flex justify-end">
              <Button
                size="sm"
                disabled={!canEdit || busy}
                data-testid="snapshot-create"
                onClick={() => setView({ kind: 'save' })}
              >
                <Save /> {messages.snapshots.save}
              </Button>
            </div>

            {snapshots.isPending && <LoadingState label={messages.app.loading} />}
            {snapshots.isError && (
              <ErrorState
                compact
                title={messages.snapshots.loadFailed}
                retryLabel={messages.app.retry}
                onRetry={() => void snapshots.refetch()}
              />
            )}
            {shown?.length === 0 && <EmptyState compact icon={History} title={messages.snapshots.empty} />}
            {shown && shown.length > 0 && (
              <div className="grid gap-4 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
                <div className="max-h-[60vh] overflow-y-auto">
                  <SnapshotTree
                    tree={tree}
                    selectedId={selectedId}
                    myId={myId}
                    emails={emails}
                    onSelect={setSelectedId}
                  />
                </div>
                <div className="border-t pt-3 md:border-t-0 md:border-l md:pt-0 md:pl-4">
                  {selected ? (
                    <SnapshotPreview
                      key={selected.id}
                      projectId={projectId}
                      snapshot={selected}
                      canEdit={canEdit}
                      busy={busy}
                      myId={myId}
                      emails={emails}
                      onRestore={() => setView({ kind: 'restore', snapshot: selected })}
                    />
                  ) : (
                    <EmptyState compact title={messages.snapshots.pickHint} />
                  )}
                </div>
              </div>
            )}
          </>
        )}
      </DialogContent>
    </Dialog>
  )
}

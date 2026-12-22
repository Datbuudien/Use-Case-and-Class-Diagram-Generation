import { Pencil, RotateCcw } from 'lucide-react'
import { useId, useState, type FormEvent } from 'react'
import { toast } from 'sonner'
import { z } from 'zod'
import { messages } from '@/messages'
import { errorMessage } from '@/shared/api/error-message'
import { formatDateTime } from '@/shared/lib/format-date'
import { Button } from '@/shared/ui/button'
import { Input } from '@/shared/ui/input'
import { Label } from '@/shared/ui/label'
import { LoadingState } from '@/shared/ui/state-view'
import { Textarea } from '@/shared/ui/textarea'
import { LABEL_MAX, NOTE_MAX, type Snapshot, type SnapshotDetail } from './api'
import { useRenameSnapshot, useSnapshotDetail } from './queries'
import { snapshotAuthor, snapshotName } from './snapshot-name'

const Named = z.object({ name: z.string() })

/** Only what a preview reads from a diagram; anything else the IR holds is left alone. */
const DiagramContent = z.object({
  actors: z.array(Named).optional(),
  useCases: z.array(Named).optional(),
  classes: z.array(Named).optional(),
  relations: z.array(z.unknown()).optional(),
})

type Counted = { counts: string[]; names: string[] }

/** What a diagram of the snapshot holds, in a line: the counts, then the names of its elements. */
function summarise(ir: unknown): Counted {
  const parsed = DiagramContent.safeParse(ir)
  if (!parsed.success) return { counts: [], names: [] }
  const { actors, useCases, classes, relations } = parsed.data
  const { counts } = messages.snapshots
  return {
    counts: [
      actors && counts.actors(actors.length),
      useCases && counts.useCases(useCases.length),
      classes && counts.classes(classes.length),
      relations && counts.relations(relations.length),
    ].filter((part): part is string => typeof part === 'string'),
    names: [...(actors ?? []), ...(useCases ?? []), ...(classes ?? [])].map((element) => element.name),
  }
}

type SnapshotPreviewProps = {
  projectId: string
  snapshot: Snapshot
  canEdit: boolean
  busy: boolean
  myId: string | undefined
  emails?: ReadonlyMap<string, string>
  onRestore: () => void
}

/** The snapshot picked in the tree: who took it and when, what it holds, and the way to rename or restore it. */
export function SnapshotPreview({ projectId, snapshot, canEdit, busy, myId, emails, onRestore }: SnapshotPreviewProps) {
  const detail = useSnapshotDetail(projectId, snapshot.id)
  const [renaming, setRenaming] = useState(false)
  const overwritten = snapshot.updatedAt !== snapshot.createdAt

  return (
    <section className="flex min-w-0 flex-col gap-3" data-testid="snapshot-preview" aria-live="polite">
      {renaming ? (
        <RenameForm projectId={projectId} snapshot={snapshot} onDone={() => setRenaming(false)} />
      ) : (
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <h3 className="truncate font-semibold" data-testid="snapshot-preview-name">
              {snapshotName(snapshot)}
            </h3>
            <p className="text-muted-foreground text-xs">
              {formatDateTime(snapshot.createdAt)} · {messages.snapshots.reasons[snapshot.reason]} ·{' '}
              {snapshotAuthor(snapshot, myId, emails)}
              {overwritten && ` · ${messages.snapshots.updatedAt(formatDateTime(snapshot.updatedAt))}`}
            </p>
          </div>
          <Button
            variant="ghost"
            size="sm"
            disabled={!canEdit || busy}
            title={canEdit ? undefined : messages.snapshots.viewerHint}
            data-testid="snapshot-rename"
            onClick={() => setRenaming(true)}
          >
            <Pencil /> {messages.snapshots.rename}
          </Button>
        </div>
      )}
      {!renaming && snapshot.note && <p className="text-sm whitespace-pre-wrap">{snapshot.note}</p>}

      {detail.isPending && <LoadingState compact label={messages.app.loading} />}
      {detail.isError && (
        <p role="alert" className="text-destructive text-sm">
          {messages.snapshots.previewFailed}
        </p>
      )}
      {detail.data && <Content detail={detail.data} />}

      <div className="flex justify-end">
        <Button
          size="sm"
          disabled={!canEdit || busy}
          title={canEdit ? undefined : messages.snapshots.viewerHint}
          data-testid="snapshot-restore"
          onClick={onRestore}
        >
          <RotateCcw /> {messages.snapshots.restore}
        </Button>
      </div>
    </section>
  )
}

function Content({ detail }: { detail: SnapshotDetail }) {
  if (detail.ir.error !== undefined) {
    return <p className="text-muted-foreground text-sm">{messages.snapshots.previewBroken}</p>
  }
  return (
    <>
      <ul className="flex flex-col gap-2" data-testid="snapshot-preview-diagrams">
        {detail.ir.diagrams.map((diagram) => {
          const { counts, names } = summarise(diagram.ir)
          return (
            <li key={diagram.id} className="bg-muted rounded-md px-3 py-2 text-sm">
              <p className="font-medium">
                {diagram.name}
                {counts.length > 0 && (
                  <span className="text-muted-foreground font-normal"> · {counts.join(' · ')}</span>
                )}
              </p>
              {names.length > 0 && <p className="text-muted-foreground line-clamp-2 text-xs">{names.join(', ')}</p>}
            </li>
          )
        })}
      </ul>
      <details className="text-xs">
        <summary className="text-muted-foreground cursor-pointer select-none">{messages.snapshots.showJson}</summary>
        <pre className="bg-muted mt-1 max-h-60 overflow-auto rounded-md p-2 font-mono text-[11px]">
          {JSON.stringify(
            detail.ir.diagrams.map((diagram) => diagram.ir),
            null,
            2,
          )}
        </pre>
      </details>
    </>
  )
}

function RenameForm({ projectId, snapshot, onDone }: { projectId: string; snapshot: Snapshot; onDone: () => void }) {
  const rename = useRenameSnapshot(projectId)
  const [label, setLabel] = useState(() => snapshotName(snapshot))
  const [note, setNote] = useState(snapshot.note ?? '')
  const ids = { name: useId(), note: useId() }
  const trimmed = label.trim()

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (trimmed === '') return
    rename.mutate(
      { snapshotId: snapshot.id, label: trimmed, note: note.trim() === '' ? null : note.trim() },
      {
        onSuccess: () => {
          toast.success(messages.snapshots.renamed)
          onDone()
        },
        onError: (error) => toast.error(errorMessage(error)),
      },
    )
  }

  return (
    <form className="flex flex-col gap-2" data-testid="snapshot-rename-form" onSubmit={submit}>
      <Label htmlFor={ids.name}>{messages.snapshots.name}</Label>
      <Input
        id={ids.name}
        value={label}
        maxLength={LABEL_MAX}
        autoFocus
        aria-invalid={trimmed === ''}
        data-testid="snapshot-rename-name"
        onChange={(event) => setLabel(event.target.value)}
      />
      <Label htmlFor={ids.note}>{messages.snapshots.note}</Label>
      <Textarea
        id={ids.note}
        value={note}
        maxLength={NOTE_MAX}
        rows={2}
        onChange={(event) => setNote(event.target.value)}
      />
      <div className="flex justify-end gap-2">
        <Button type="button" variant="ghost" size="sm" disabled={rename.isPending} onClick={onDone}>
          {messages.snapshots.cancel}
        </Button>
        <Button
          type="submit"
          size="sm"
          disabled={rename.isPending || trimmed === ''}
          data-testid="snapshot-rename-save"
        >
          {rename.isPending ? messages.snapshots.saving : messages.snapshots.submit}
        </Button>
      </div>
    </form>
  )
}

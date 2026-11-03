import { useId, useState, type FormEvent } from 'react'
import { messages } from '@/messages'
import { Button } from '@/shared/ui/button'
import { Input } from '@/shared/ui/input'
import { Label } from '@/shared/ui/label'
import { Textarea } from '@/shared/ui/textarea'
import { LABEL_MAX, NOTE_MAX, type Snapshot } from './api'
import type { SaveRequest } from './queries'
import { snapshotName, suggestedName } from './snapshot-name'

type SaveSnapshotFormProps = {
  /** The newest manual snapshot, the only one that may be overwritten; undefined when there is none. */
  latest: Snapshot | undefined
  busy: boolean
  onSubmit: (request: SaveRequest) => void
  onCancel: () => void
}

type Mode = 'new' | 'overwrite'

/**
 * Saving the current state: a new snapshot, or the newest manual one overwritten in place. Overwriting loses what that
 * snapshot held, so it asks once more before it goes ahead; automatic snapshots are not offered at all.
 */
export function SaveSnapshotForm({ latest, busy, onSubmit, onCancel }: SaveSnapshotFormProps) {
  const [mode, setMode] = useState<Mode>('new')
  const [label, setLabel] = useState(() => suggestedName('manual'))
  const [note, setNote] = useState('')
  const [touched, setTouched] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const ids = { name: useId(), note: useId(), error: useId() }
  const trimmed = label.trim()
  const error = trimmed === '' ? messages.snapshots.nameRequired : null

  const choose = (next: Mode) => {
    setMode(next)
    setConfirming(false)
    // Overwriting starts from what the snapshot is called and says now; a new one from a fresh name.
    if (next === 'overwrite' && latest) {
      setLabel(snapshotName(latest))
      setNote(latest.note ?? '')
    } else {
      setLabel(suggestedName('manual'))
      setNote('')
    }
  }

  const request = (): SaveRequest => ({
    label: trimmed,
    note: note.trim() === '' ? null : note.trim(),
    overwrite: mode === 'overwrite' && latest ? latest.id : null,
  })

  const submit = (event: FormEvent) => {
    event.preventDefault()
    setTouched(true)
    if (error !== null) return
    if (mode === 'overwrite' && !confirming) {
      setConfirming(true)
      return
    }
    onSubmit(request())
  }

  return (
    <form className="flex flex-col gap-3" data-testid="snapshot-save-form" onSubmit={submit}>
      <fieldset className="flex flex-col gap-1.5" disabled={busy || confirming}>
        <legend className="sr-only">{messages.snapshots.saveTitle}</legend>
        <label className="flex items-center gap-2 text-sm">
          <input
            type="radio"
            name="snapshot-mode"
            checked={mode === 'new'}
            data-testid="snapshot-mode-new"
            onChange={() => choose('new')}
          />
          {messages.snapshots.modeNew}
        </label>
        <label className="flex items-center gap-2 text-sm has-disabled:opacity-50">
          <input
            type="radio"
            name="snapshot-mode"
            checked={mode === 'overwrite'}
            disabled={!latest}
            data-testid="snapshot-mode-overwrite"
            onChange={() => choose('overwrite')}
          />
          {messages.snapshots.modeOverwrite}
        </label>
        <p className="text-muted-foreground pl-6 text-xs">
          {latest ? messages.snapshots.overwriteTarget(snapshotName(latest)) : messages.snapshots.overwriteNone}
        </p>
      </fieldset>

      <div className="flex flex-col gap-1.5">
        <Label htmlFor={ids.name}>{messages.snapshots.name}</Label>
        <Input
          id={ids.name}
          value={label}
          maxLength={LABEL_MAX}
          autoFocus
          disabled={busy || confirming}
          aria-invalid={touched && error !== null}
          aria-describedby={touched && error !== null ? ids.error : undefined}
          data-testid="snapshot-name"
          onChange={(event) => setLabel(event.target.value)}
        />
        {touched && error !== null && (
          <p id={ids.error} className="text-destructive text-xs">
            {error}
          </p>
        )}
      </div>
      <div className="flex flex-col gap-1.5">
        <Label htmlFor={ids.note}>{messages.snapshots.note}</Label>
        <Textarea
          id={ids.note}
          value={note}
          maxLength={NOTE_MAX}
          rows={2}
          disabled={busy || confirming}
          data-testid="snapshot-note"
          onChange={(event) => setNote(event.target.value)}
        />
      </div>

      {confirming && latest ? (
        <div
          role="alert"
          className="border-destructive/40 bg-destructive/5 flex flex-col gap-2 rounded-lg border px-2.5 py-2 text-sm"
        >
          <p>{messages.snapshots.overwriteConfirm(snapshotName(latest))}</p>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="ghost" size="sm" disabled={busy} onClick={() => setConfirming(false)}>
              {messages.snapshots.back}
            </Button>
            <Button
              type="submit"
              variant="destructive"
              size="sm"
              disabled={busy}
              data-testid="snapshot-overwrite-confirm"
            >
              {busy ? messages.snapshots.saving : messages.snapshots.confirmOverwrite}
            </Button>
          </div>
        </div>
      ) : (
        <div className="flex justify-end gap-2">
          <Button type="button" variant="ghost" disabled={busy} onClick={onCancel}>
            {messages.snapshots.cancel}
          </Button>
          <Button type="submit" disabled={busy} data-testid="snapshot-save-submit">
            {busy ? messages.snapshots.saving : messages.snapshots.submit}
          </Button>
        </div>
      )}
    </form>
  )
}

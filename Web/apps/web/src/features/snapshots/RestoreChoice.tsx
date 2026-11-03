import { TriangleAlert } from 'lucide-react'
import { useId, useState, type FormEvent } from 'react'
import { messages } from '@/messages'
import { Button } from '@/shared/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/shared/ui/dialog'
import { Input } from '@/shared/ui/input'
import { Label } from '@/shared/ui/label'
import { LABEL_MAX, type SnapshotText } from './api'
import { suggestedName } from './snapshot-name'

type RestoreChoiceFormProps = {
  busy: boolean
  /** `save` is the name to keep the current state under, or null for "don't save". */
  onChoose: (save: SnapshotText | null) => void
  onCancel: () => void
}

/**
 * The question asked before every restore: keep the state that is about to be replaced, or not. Saving is the
 * default — the name field has the focus and Enter saves — because the other answer cannot be taken back, which the
 * form says in so many words rather than leaving it to be found out.
 */
export function RestoreChoiceForm({ busy, onChoose, onCancel }: RestoreChoiceFormProps) {
  const [label, setLabel] = useState(() => suggestedName('before_restore'))
  const [touched, setTouched] = useState(false)
  const nameId = useId()
  const errorId = useId()
  const trimmed = label.trim()
  const error = trimmed === '' ? messages.snapshots.nameRequired : null

  const save = (event: FormEvent) => {
    event.preventDefault()
    setTouched(true)
    if (error === null) onChoose({ label: trimmed, note: null })
  }

  return (
    <form className="flex flex-col gap-3" data-testid="restore-choice" onSubmit={save}>
      <p className="text-sm font-medium">{messages.snapshots.restoreQuestion}</p>
      <div className="flex flex-col gap-1.5">
        <Label htmlFor={nameId}>{messages.snapshots.restoreSaveName}</Label>
        <Input
          id={nameId}
          value={label}
          maxLength={LABEL_MAX}
          // The default answer: Enter saves, then restores.
          autoFocus
          disabled={busy}
          aria-invalid={touched && error !== null}
          aria-describedby={touched && error !== null ? errorId : undefined}
          data-testid="restore-save-name"
          onChange={(event) => setLabel(event.target.value)}
        />
        {touched && error !== null && (
          <p id={errorId} className="text-destructive text-xs">
            {error}
          </p>
        )}
      </div>
      <p
        className="flex items-start gap-2 rounded-lg border border-amber-500/40 bg-amber-500/10 px-2.5 py-2 text-xs"
        data-testid="restore-discard-warning"
      >
        <TriangleAlert className="mt-0.5 size-3.5 shrink-0 text-amber-600 dark:text-amber-400" aria-hidden />
        {messages.snapshots.restoreDiscardWarning}
      </p>
      <div className="flex flex-wrap justify-end gap-2">
        <Button type="button" variant="ghost" disabled={busy} data-testid="restore-choice-cancel" onClick={onCancel}>
          {messages.snapshots.cancel}
        </Button>
        <Button
          type="button"
          variant="outline"
          className="text-destructive"
          disabled={busy}
          data-testid="restore-choice-discard"
          onClick={() => onChoose(null)}
        >
          {messages.snapshots.restoreDiscard}
        </Button>
        <Button type="submit" disabled={busy} data-testid="restore-choice-save">
          {busy ? messages.snapshots.restoring : messages.snapshots.restoreSave}
        </Button>
      </div>
    </form>
  )
}

type RestoreChoiceDialogProps = RestoreChoiceFormProps & {
  open: boolean
  title: string
  description: string
}

/** The same question on its own, for a restore started outside the snapshot dialog (undoing an AI turn). */
export function RestoreChoiceDialog({ open, title, description, busy, onChoose, onCancel }: RestoreChoiceDialogProps) {
  return (
    <Dialog open={open} onOpenChange={(next) => !next && !busy && onCancel()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>
        {open && <RestoreChoiceForm busy={busy} onChoose={onChoose} onCancel={onCancel} />}
      </DialogContent>
    </Dialog>
  )
}

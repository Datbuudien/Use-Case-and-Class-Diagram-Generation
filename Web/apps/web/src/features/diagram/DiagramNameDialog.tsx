import { useId, useState, type FormEvent } from 'react'
import { messages } from '@/messages'
import { Button } from '@/shared/ui/button'
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '@/shared/ui/dialog'
import { Input } from '@/shared/ui/input'
import { Label } from '@/shared/ui/label'
import { isBlank } from './naming-hints'

export type DiagramNameDialogProps = {
  /** The diagram being renamed; null keeps the dialog closed. */
  diagram: { id: string; name: string } | null
  onClose: () => void
  onRename: (diagramId: string, name: string) => void
}

/** Asks for the new name of a diagram tab. */
export function DiagramNameDialog({ diagram, onClose, onRename }: DiagramNameDialogProps) {
  return (
    <Dialog open={diagram !== null} onOpenChange={(open) => !open && onClose()}>
      {/* The form is the whole content, so there is nothing to describe beyond the title. */}
      <DialogContent aria-describedby={undefined} data-testid="diagram-rename-dialog">
        <DialogHeader>
          <DialogTitle>{messages.diagram.renameTitle}</DialogTitle>
        </DialogHeader>
        {diagram && (
          <RenameForm
            key={diagram.id}
            name={diagram.name}
            onCancel={onClose}
            onSubmit={(name) => onRename(diagram.id, name)}
          />
        )}
      </DialogContent>
    </Dialog>
  )
}

function RenameForm({
  name,
  onCancel,
  onSubmit,
}: {
  name: string
  onCancel: () => void
  onSubmit: (name: string) => void
}) {
  const id = useId()
  const [draft, setDraft] = useState(name)
  const blank = isBlank(draft)

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!blank) onSubmit(draft.trim())
  }

  return (
    <form className="grid gap-4" onSubmit={submit} noValidate>
      <div className="grid gap-2">
        <Label htmlFor={id}>{messages.diagram.name}</Label>
        <Input
          id={id}
          autoFocus
          maxLength={120}
          value={draft}
          aria-invalid={blank}
          onFocus={(event) => event.target.select()}
          onChange={(event) => setDraft(event.target.value)}
        />
        {blank && (
          <p role="alert" className="text-destructive text-xs">
            {messages.diagram.nameRequired}
          </p>
        )}
      </div>
      <DialogFooter>
        <Button type="button" variant="outline" onClick={onCancel}>
          {messages.app.cancel}
        </Button>
        <Button type="submit" disabled={blank} data-testid="diagram-rename-submit">
          {messages.diagram.save}
        </Button>
      </DialogFooter>
    </form>
  )
}

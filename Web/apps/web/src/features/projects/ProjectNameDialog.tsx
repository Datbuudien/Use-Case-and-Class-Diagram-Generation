import { useState, type FormEvent, type ReactNode } from 'react'
import { messages } from '@/messages/vi'
import { errorMessage } from '@/shared/api/error-message'
import { Button } from '@/shared/ui/button'
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger } from '@/shared/ui/dialog'
import { Input } from '@/shared/ui/input'
import { Label } from '@/shared/ui/label'
import { PROJECT_NAME_MAX_LENGTH } from './api'

type ProjectNameDialogProps = {
  open: boolean
  onOpenChange: (open: boolean) => void
  title: string
  submitLabel: string
  pendingLabel: string
  /** Empty when creating, the current name when renaming. */
  defaultName?: string
  pending: boolean
  error: unknown
  onSubmit: (name: string) => void
  /** Left out when the dialog is opened from elsewhere, as the card menu does. */
  trigger?: ReactNode
  testId: string
}

/**
 * The one form behind "create a project" and "rename a project": both ask for a name, refuse the same names, and
 * report a refusal from the server the same way.
 */
export function ProjectNameDialog({
  open,
  onOpenChange,
  title,
  submitLabel,
  pendingLabel,
  defaultName = '',
  pending,
  error,
  onSubmit,
  trigger,
  testId,
}: ProjectNameDialogProps) {
  const [name, setName] = useState(defaultName)
  const [touched, setTouched] = useState(false)
  const trimmed = name.trim()
  const invalid =
    trimmed === ''
      ? messages.projects.nameRequired
      : trimmed.length > PROJECT_NAME_MAX_LENGTH
        ? messages.projects.nameTooLong(PROJECT_NAME_MAX_LENGTH)
        : null

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setTouched(true)
    if (invalid === null) onSubmit(trimmed)
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        // Reopening starts from the name as it is now, not from what was typed and abandoned last time.
        if (next) {
          setName(defaultName)
          setTouched(false)
        }
        onOpenChange(next)
      }}
    >
      {trigger && <DialogTrigger asChild>{trigger}</DialogTrigger>}
      {/* The form is the whole content, so there is nothing to describe beyond the title. */}
      <DialogContent aria-describedby={undefined}>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
        </DialogHeader>
        <form className="grid gap-4" onSubmit={submit} noValidate>
          <div className="grid gap-2">
            <Label htmlFor={`${testId}-name`}>{messages.projects.name}</Label>
            <Input
              id={`${testId}-name`}
              name="name"
              value={name}
              autoFocus
              maxLength={PROJECT_NAME_MAX_LENGTH}
              placeholder={messages.projects.namePlaceholder}
              aria-invalid={touched && invalid !== null}
              onChange={(event) => setName(event.target.value)}
            />
          </div>
          {touched && invalid !== null && (
            <p role="alert" className="text-destructive text-sm">
              {invalid}
            </p>
          )}
          {error !== null && (
            <p role="alert" className="text-destructive text-sm">
              {errorMessage(error)}
            </p>
          )}
          <div className="flex justify-end gap-2">
            <Button type="button" variant="ghost" disabled={pending} onClick={() => onOpenChange(false)}>
              {messages.projects.cancel}
            </Button>
            <Button type="submit" disabled={pending} data-testid={`${testId}-submit`}>
              {pending ? pendingLabel : submitLabel}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  )
}

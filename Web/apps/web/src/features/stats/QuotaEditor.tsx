import { useId, useState } from 'react'
import { toast } from 'sonner'
import { shortAccount } from '@/features/projects'
import { messages } from '@/messages/vi'
import { errorMessage } from '@/shared/api/error-message'
import { formatInteger } from '@/shared/lib/format-number'
import { Button } from '@/shared/ui/button'
import { Input } from '@/shared/ui/input'
import { Label } from '@/shared/ui/label'
import { MAX_DAILY_TOKENS } from './api'
import { parseLimit, parseUserId } from './helpers'
import { useQuotaLimits, useSaveQuota, useUserQuota } from './queries'

const text = messages.stats.editor

type QuotaEditorProps = {
  /** The account picked elsewhere (top users, overrides); the editor is remounted with a new key on each pick. */
  initialUserId?: string
  onSelect: (userId: string) => void
}

/**
 * Gives one account a daily token limit of its own, or puts it back on the default. The service applies the change on
 * the account's next AI request; 0 stops it from starting AI jobs.
 */
export function QuotaEditor({ initialUserId = '', onSelect }: QuotaEditorProps) {
  const id = useId()
  const [userId, setUserId] = useState(initialUserId)
  const [limit, setLimit] = useState('')
  const limits = useQuotaLimits()
  const validId = parseUserId(userId)
  const current = useUserQuota(validId)
  const save = useSaveQuota()
  const parsedLimit = parseLimit(limit)
  const showIdError = userId.trim() !== '' && validId === null
  const showLimitError = limit.trim() !== '' && parsedLimit === null

  const submit = (next: number | null) => {
    if (validId === null) return
    save.mutate(
      { userId: validId, limit: next },
      {
        onSuccess: () => {
          setLimit('')
          toast.success(next === null ? text.cleared : text.saved)
        },
        onError: (error) => toast.error(errorMessage(error)),
      },
    )
  }

  return (
    <div className="flex flex-col gap-4" data-testid="quota-editor">
      {limits.data && (
        <p className="text-muted-foreground text-xs" data-testid="quota-default">
          {text.defaultLimit(formatInteger(limits.data.defaultLimit))}
        </p>
      )}
      <form
        className="grid gap-3 sm:grid-cols-[1fr_12rem_auto] sm:items-start"
        onSubmit={(event) => {
          event.preventDefault()
          if (parsedLimit !== null) submit(parsedLimit)
        }}
      >
        <div className="flex flex-col gap-1">
          <Label htmlFor={`${id}-user`} className="text-xs">
            {text.userId}
          </Label>
          <Input
            id={`${id}-user`}
            value={userId}
            autoComplete="off"
            spellCheck={false}
            aria-invalid={showIdError}
            data-testid="quota-user-id"
            className="font-mono text-xs"
            onChange={(event) => setUserId(event.target.value)}
          />
          {showIdError && <p className="text-destructive text-[11px]">{text.userIdInvalid}</p>}
        </div>
        <div className="flex flex-col gap-1">
          <Label htmlFor={`${id}-limit`} className="text-xs">
            {text.limit}
          </Label>
          <Input
            id={`${id}-limit`}
            value={limit}
            inputMode="numeric"
            autoComplete="off"
            aria-invalid={showLimitError}
            data-testid="quota-limit"
            placeholder={current.data ? String(current.data.limit) : undefined}
            onChange={(event) => setLimit(event.target.value)}
          />
          {showLimitError && (
            <p className="text-destructive text-[11px]">{text.limitInvalid(formatInteger(MAX_DAILY_TOKENS))}</p>
          )}
        </div>
        <div className="flex gap-2 sm:pt-5">
          <Button
            type="submit"
            size="sm"
            disabled={validId === null || parsedLimit === null || save.isPending}
            data-testid="quota-save"
          >
            {save.isPending ? text.saving : text.save}
          </Button>
          <Button
            type="button"
            size="sm"
            variant="outline"
            disabled={validId === null || !current.data?.overridden || save.isPending}
            data-testid="quota-reset"
            onClick={() => submit(null)}
          >
            {text.reset}
          </Button>
        </div>
      </form>
      {current.data && (
        <p className="text-xs tabular-nums" data-testid="quota-current" data-limit={current.data.limit}>
          {text.current(formatInteger(current.data.used), formatInteger(current.data.limit))} ·{' '}
          {current.data.overridden ? text.currentOwn : text.currentDefault}
        </p>
      )}
      {current.isError && <p className="text-destructive text-xs">{errorMessage(current.error)}</p>}
      <div className="flex flex-col gap-1.5">
        <h3 className="text-xs font-medium">{text.overrides}</h3>
        {limits.data?.overrides.length === 0 ? (
          <p className="text-muted-foreground text-xs">{text.overridesEmpty}</p>
        ) : (
          <ul className="flex flex-wrap gap-1.5" data-testid="quota-overrides">
            {limits.data?.overrides.map((entry) => (
              <li key={entry.userId}>
                <Button
                  variant="outline"
                  size="xs"
                  title={entry.userId}
                  className="font-mono"
                  onClick={() => onSelect(entry.userId)}
                >
                  {shortAccount(entry.userId)} · {formatInteger(entry.dailyTokenLimit)}
                </Button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}

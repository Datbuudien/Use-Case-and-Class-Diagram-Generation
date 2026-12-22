import { useId, useState } from 'react'
import { toast } from 'sonner'
import { shortAccount } from '@/features/projects'
import { messages } from '@/messages'
import { errorMessage } from '@/shared/api/error-message'
import { formatInteger } from '@/shared/lib/format-number'
import { cn } from '@/shared/lib/utils'
import { Button } from '@/shared/ui/button'
import { Input } from '@/shared/ui/input'
import { Label } from '@/shared/ui/label'
import { MAX_DAILY_TOKENS } from './api'
import { parseEmail, parseLimit } from './helpers'
import { useQuotaLimits, useSaveQuota } from './queries'

const text = messages.stats.editor

type QuotaEditorProps = {
  /** The email picked elsewhere (top users, overrides); the editor is remounted with a new key on each pick. */
  initialEmail?: string
  onSelect: (email: string) => void
}

/**
 * Gives the account of an email a daily token limit of its own, or puts it back on the default: the administrator
 * types the email and acts, the service finds the account. The change applies on the account's next AI request; 0
 * stops it from starting AI jobs.
 */
export function QuotaEditor({ initialEmail = '', onSelect }: QuotaEditorProps) {
  const id = useId()
  const [email, setEmail] = useState(initialEmail)
  const [limit, setLimit] = useState('')
  const limits = useQuotaLimits()
  const save = useSaveQuota()
  const validEmail = parseEmail(email)
  const parsedLimit = parseLimit(limit)
  const showEmailError = email.trim() !== '' && validEmail === null
  const showLimitError = limit.trim() !== '' && parsedLimit === null
  const result = save.data

  const submit = (next: number | null) => {
    if (validEmail === null) return
    save.mutate(
      { email: validEmail, limit: next },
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
          <Label htmlFor={`${id}-email`} className="text-xs">
            {text.email}
          </Label>
          <Input
            id={`${id}-email`}
            type="email"
            value={email}
            autoComplete="off"
            spellCheck={false}
            placeholder={text.emailPlaceholder}
            aria-invalid={showEmailError}
            data-testid="quota-email"
            onChange={(event) => setEmail(event.target.value)}
          />
          {showEmailError && <p className="text-destructive text-[11px]">{text.emailInvalid}</p>}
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
            onChange={(event) => setLimit(event.target.value)}
          />
          {showLimitError && (
            <p className="text-destructive text-[11px]">{text.limitInvalid(formatInteger(MAX_DAILY_TOKENS))}</p>
          )}
        </div>
        <div className="flex gap-2 sm:pt-5">
          <Button
            type="submit"
            loading={save.isPending}
            disabled={validEmail === null || parsedLimit === null}
            data-testid="quota-save"
          >
            {save.isPending ? text.saving : text.save}
          </Button>
          <Button
            type="button"
            variant="outline"
            disabled={validEmail === null || save.isPending}
            data-testid="quota-reset"
            onClick={() => submit(null)}
          >
            {text.reset}
          </Button>
        </div>
      </form>
      {result && (
        <p className="text-xs tabular-nums" data-testid="quota-current" data-limit={result.limit}>
          {text.current(
            result.email ?? shortAccount(result.userId),
            formatInteger(result.used),
            formatInteger(result.limit),
          )}{' '}
          · {result.overridden ? text.currentOwn : text.currentDefault}
        </p>
      )}
      <div className="flex flex-col gap-1.5">
        <h3 className="text-xs font-medium">{text.overrides}</h3>
        {limits.data?.overrides.length === 0 ? (
          <p className="text-muted-foreground text-xs">{text.overridesEmpty}</p>
        ) : (
          <ul className="flex flex-wrap gap-1.5" data-testid="quota-overrides">
            {limits.data?.overrides.map((entry) => (
              <li key={entry.userId} className="max-w-full">
                <Button
                  variant="outline"
                  size="xs"
                  disabled={!entry.email}
                  className={cn('max-w-full', !entry.email && 'font-mono')}
                  title={entry.email ?? undefined}
                  onClick={() => entry.email && onSelect(entry.email)}
                >
                  <span className="truncate">{entry.email ?? shortAccount(entry.userId)}</span>{' '}
                  <span className="shrink-0">· {formatInteger(entry.dailyTokenLimit)}</span>
                </Button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}

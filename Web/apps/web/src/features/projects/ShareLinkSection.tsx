import { Copy, Eye, Link2, Pencil } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { toast } from 'sonner'
import { messages } from '@/messages'
import { errorMessage } from '@/shared/api/error-message'
import { copyText } from '@/shared/lib/clipboard'
import { formatDateTime } from '@/shared/lib/format-date'
import { Badge } from '@/shared/ui/badge'
import { Button } from '@/shared/ui/button'
import { Input } from '@/shared/ui/input'
import { Label } from '@/shared/ui/label'
import { NativeSelect } from '@/shared/ui/native-select'
import { Skeleton } from '@/shared/ui/skeleton'
import { shareUrl, type CreatedShareLink, type ShareLink, type SharedRole } from './api'
import { useCreateShareLink, useRevokeShareLink, useShareLinks } from './queries'

/** What a link may last. The service defaults to 7 days and refuses anything past 30. */
const EXPIRY_CHOICES = [1, 7, 30]

/**
 * Invitation links of one project (F4). The raw token exists only in the answer that created it — it is stored
 * hashed — so the address is shown once, in a box that stays until the dialog is closed.
 */
export function ShareLinkSection({ projectId, open }: { projectId: string; open: boolean }) {
  const links = useShareLinks(projectId, open)
  const create = useCreateShareLink(projectId)
  const revoke = useRevokeShareLink(projectId)
  const [role, setRole] = useState<SharedRole>('editor')
  const [expiresInDays, setExpiresInDays] = useState(7)
  const [created, setCreated] = useState<CreatedShareLink | null>(null)

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    create.mutate(
      { role, expiresInDays },
      {
        onSuccess: (link) => {
          setCreated(link)
          toast.success(messages.share.linkCreated)
        },
        onError: (error) => toast.error(errorMessage(error)),
      },
    )
  }

  return (
    <section className="grid gap-3">
      <h3 className="text-sm font-semibold">{messages.share.linksTitle}</h3>

      <form className="grid grid-cols-2 items-end gap-3 sm:grid-cols-[1fr_1fr_auto]" onSubmit={submit}>
        <div className="grid gap-1.5">
          <Label htmlFor="share-role">{messages.share.role}</Label>
          <NativeSelect
            id="share-role"
            value={role}
            aria-describedby="share-role-hint"
            onChange={(event) => setRole(event.target.value as SharedRole)}
          >
            <option value="editor">{messages.projects.roles.editor}</option>
            <option value="viewer">{messages.projects.roles.viewer}</option>
          </NativeSelect>
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor="share-expiry">{messages.share.expiresIn}</Label>
          <NativeSelect
            id="share-expiry"
            value={String(expiresInDays)}
            onChange={(event) => setExpiresInDays(Number(event.target.value))}
          >
            {EXPIRY_CHOICES.map((days) => (
              <option key={days} value={days}>
                {messages.share.days(days)}
              </option>
            ))}
          </NativeSelect>
        </div>
        <Button
          type="submit"
          loading={create.isPending}
          className="col-span-2 sm:col-span-1"
          data-testid="share-create"
        >
          {!create.isPending && <Link2 />} {create.isPending ? messages.share.creating : messages.share.createLink}
        </Button>
        <p id="share-role-hint" className="text-muted-foreground col-span-full -mt-1 text-xs">
          {messages.share.roleHints[role]}
        </p>
      </form>

      {created !== null && <NewLinkBox link={created} />}

      {links.isPending && <Skeleton className="h-10" />}
      {links.isError && (
        <p role="alert" className="text-destructive text-sm">
          {messages.share.linksLoadFailed}
        </p>
      )}
      {links.data?.length === 0 && <p className="text-muted-foreground text-sm">{messages.share.linksEmpty}</p>}
      {links.data && links.data.length > 0 && (
        <ul className="max-h-44 divide-y overflow-y-auto rounded-lg border" data-testid="share-link-list">
          {links.data.map((link) => (
            <li
              key={link.id}
              className="flex min-h-11 items-center justify-between gap-2 px-3 py-1.5 text-sm"
              data-testid="share-link-row"
            >
              <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
                <Badge tone={link.active ? 'primary' : 'neutral'}>
                  {link.role === 'editor' ? <Pencil aria-hidden /> : <Eye aria-hidden />}
                  {messages.projects.roles[link.role]}
                </Badge>
                <span className="text-muted-foreground text-xs">{status(link)}</span>
              </span>
              {link.active && (
                <Button
                  size="sm"
                  variant="outline"
                  disabled={revoke.isPending}
                  data-testid="share-revoke"
                  onClick={() =>
                    revoke.mutate(link.id, {
                      onSuccess: () => toast.success(messages.share.revoked),
                      onError: (error) => toast.error(errorMessage(error)),
                    })
                  }
                >
                  {revoke.isPending && revoke.variables === link.id ? messages.share.revoking : messages.share.revoke}
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

/** The address of a fresh invitation. Copying can be refused by the browser, and then it says so. */
function NewLinkBox({ link }: { link: CreatedShareLink }) {
  const url = shareUrl(link.token)

  const copy = async () => {
    const copied = await copyText(url)
    if (copied) toast.success(messages.share.copied)
    else toast.error(messages.share.copyFailed)
  }

  return (
    <div className="border-ring bg-accent/50 grid gap-2 rounded-lg border p-3" data-testid="share-new-link">
      <Label htmlFor="share-new-url">{messages.share.newLinkLabel}</Label>
      <div className="flex gap-2">
        <Input
          id="share-new-url"
          readOnly
          value={url}
          onFocus={(event) => event.target.select()}
          className="font-mono text-xs"
        />
        <Button data-testid="share-copy" onClick={() => void copy()}>
          <Copy /> {messages.share.copy}
        </Button>
      </div>
      <p className="text-muted-foreground text-xs">{messages.share.newLinkHint}</p>
    </div>
  )
}

/** A revoked link is also inactive, so the reason it stopped working is decided in this order. */
function status(link: ShareLink): string {
  if (link.revokedAt !== null) return messages.share.linkRevoked
  if (!link.active) return messages.share.linkExpired
  return messages.share.linkActive(formatDateTime(link.expiresAt))
}

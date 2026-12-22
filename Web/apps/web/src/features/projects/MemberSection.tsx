import { UserMinus } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { messages } from '@/messages'
import { cn } from '@/shared/lib/utils'
import { errorMessage } from '@/shared/api/error-message'
import { formatDateTime } from '@/shared/lib/format-date'
import { Avatar } from '@/shared/ui/avatar'
import { Badge } from '@/shared/ui/badge'
import { Button } from '@/shared/ui/button'
import { IconButton } from '@/shared/ui/icon-button'
import { NativeSelect } from '@/shared/ui/native-select'
import { Skeleton } from '@/shared/ui/skeleton'
import { shortAccount } from './account'
import { SharedRoleSchema, type ProjectMember, type SharedRole } from './api'
import { useChangeMemberRole, useProjectDetail, useRemoveMember } from './queries'

const ROLES = SharedRoleSchema.options

/**
 * Who can open the project, and with which role (F4). Only an owner reaches this; the account that is signed in is
 * shown without controls, because demoting or removing yourself here would take the dialog away mid-action.
 */
export function MemberSection({
  projectId,
  open,
  currentUserId,
}: {
  projectId: string
  open: boolean
  currentUserId: string
}) {
  const detail = useProjectDetail(projectId, open)
  const changeRole = useChangeMemberRole(projectId)
  const remove = useRemoveMember(projectId)
  const [confirming, setConfirming] = useState<string | null>(null)
  const busy = changeRole.isPending || remove.isPending

  return (
    <section className="grid gap-3">
      <h3 className="text-sm font-semibold">{messages.share.membersTitle}</h3>

      {detail.isPending && <Skeleton className="h-24" />}
      {detail.isError && (
        <p role="alert" className="text-destructive text-sm">
          {messages.share.membersLoadFailed}
        </p>
      )}
      {detail.data && (
        <>
          <ul className="max-h-60 divide-y overflow-y-auto rounded-lg border" data-testid="member-list">
            {detail.data.members.map((member) => (
              <MemberRow
                key={member.userId}
                member={member}
                isMe={member.userId === currentUserId}
                busy={busy}
                confirming={confirming === member.userId}
                onRole={(role) =>
                  changeRole.mutate(
                    { userId: member.userId, role },
                    {
                      onSuccess: () => toast.success(messages.share.roleChanged),
                      onError: (error) => toast.error(errorMessage(error)),
                    },
                  )
                }
                onAsk={() => setConfirming(member.userId)}
                onCancel={() => setConfirming(null)}
                onConfirm={() =>
                  remove.mutate(member.userId, {
                    onSuccess: () => {
                      setConfirming(null)
                      toast.success(messages.share.memberRemoved)
                    },
                    onError: (error) => toast.error(errorMessage(error)),
                  })
                }
              />
            ))}
          </ul>
          {/* Only when the auth service could not name somebody: then the short id stands in for the email. */}
          {detail.data.members.some((member) => member.userId !== currentUserId && !member.email) && (
            <p className="text-muted-foreground text-xs">{messages.share.membersHint}</p>
          )}
        </>
      )}
    </section>
  )
}

type MemberRowProps = {
  member: ProjectMember
  isMe: boolean
  busy: boolean
  confirming: boolean
  onRole: (role: SharedRole) => void
  onAsk: () => void
  onCancel: () => void
  onConfirm: () => void
}

function MemberRow({ member, isMe, busy, confirming, onRole, onAsk, onCancel, onConfirm }: MemberRowProps) {
  const account = member.email ?? shortAccount(member.userId)

  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-2 px-3 py-2 text-sm" data-testid="member-row">
      <Avatar name={account} initials={account.slice(0, 2).toUpperCase()} aria-hidden />
      <div className="min-w-0 flex-1 basis-40">
        {/* The account id only tells other members apart; you know which one is you. */}
        <p className="font-medium break-all">
          {isMe ? messages.share.you : <span className={cn(!member.email && 'font-mono')}>{account}</span>}
        </p>
        <p className="text-muted-foreground text-xs">{messages.share.joinedAt(formatDateTime(member.joinedAt))}</p>
      </div>

      {isMe || member.role === 'owner' ? (
        <Badge>{messages.projects.roles[member.role]}</Badge>
      ) : confirming ? (
        <div className="flex items-center gap-2">
          <span className="text-xs">{messages.share.removeMemberTitle}</span>
          <Button size="sm" variant="danger" loading={busy} data-testid="member-remove-confirm" onClick={onConfirm}>
            {messages.share.removeMemberConfirm}
          </Button>
          <Button size="sm" variant="outline" disabled={busy} onClick={onCancel}>
            {messages.projects.cancel}
          </Button>
        </div>
      ) : (
        <div className="flex items-center gap-1">
          <NativeSelect
            aria-label={messages.share.memberRole(account)}
            value={member.role}
            disabled={busy}
            data-testid="member-role"
            onChange={(event) => {
              const role = SharedRoleSchema.safeParse(event.target.value)
              if (role.success) onRole(role.data)
            }}
          >
            {ROLES.map((role) => (
              <option key={role} value={role}>
                {messages.projects.roles[role]}
              </option>
            ))}
          </NativeSelect>
          <IconButton
            label={messages.share.removeMember}
            disabled={busy}
            className="hover:text-destructive"
            data-testid="member-remove"
            onClick={onAsk}
          >
            <UserMinus />
          </IconButton>
        </div>
      )}
    </li>
  )
}

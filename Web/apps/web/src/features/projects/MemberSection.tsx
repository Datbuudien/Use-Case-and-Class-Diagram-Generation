import { UserMinus } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { messages } from '@/messages'
import { cn } from '@/shared/lib/utils'
import { errorMessage } from '@/shared/api/error-message'
import { formatDateTime } from '@/shared/lib/format-date'
import { Button } from '@/shared/ui/button'
import { NativeSelect } from '@/shared/ui/native-select'
import { shortAccount } from './account'
import type { ProjectMember, ProjectRole } from './api'
import { useChangeMemberRole, useProjectDetail, useRemoveMember } from './queries'

const ROLES: ProjectRole[] = ['owner', 'editor', 'viewer']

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
      <h3 className="text-muted-foreground text-xs font-medium tracking-wide uppercase">
        {messages.share.membersTitle}
      </h3>

      {detail.isPending && <p className="text-muted-foreground text-sm">{messages.app.loading}</p>}
      {detail.isError && (
        <p role="alert" className="text-destructive text-sm">
          {messages.share.membersLoadFailed}
        </p>
      )}
      {detail.data && (
        <>
          <ul data-testid="member-list">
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
  onRole: (role: ProjectRole) => void
  onAsk: () => void
  onCancel: () => void
  onConfirm: () => void
}

function MemberRow({ member, isMe, busy, confirming, onRole, onAsk, onCancel, onConfirm }: MemberRowProps) {
  const account = member.email ?? shortAccount(member.userId)

  return (
    <li className="flex flex-wrap items-center justify-between gap-2 border-t py-2 text-sm" data-testid="member-row">
      <div className="min-w-0">
        {/* The account id only tells other members apart; you know which one is you. */}
        <p className="font-medium break-all">
          {isMe ? messages.share.you : <span className={cn(!member.email && 'font-mono')}>{account}</span>}
        </p>
        <p className="text-muted-foreground text-xs">{messages.share.joinedAt(formatDateTime(member.joinedAt))}</p>
      </div>

      {isMe ? (
        <span className="text-muted-foreground">{messages.projects.roles[member.role]}</span>
      ) : confirming ? (
        <div className="flex items-center gap-2">
          <span className="text-xs">{messages.share.removeMemberTitle}</span>
          <Button
            size="sm"
            variant="destructive"
            disabled={busy}
            data-testid="member-remove-confirm"
            onClick={onConfirm}
          >
            {messages.share.removeMemberConfirm}
          </Button>
          <Button size="sm" variant="ghost" disabled={busy} onClick={onCancel}>
            {messages.projects.cancel}
          </Button>
        </div>
      ) : (
        <div className="flex items-center gap-2">
          <NativeSelect
            aria-label={messages.share.memberRole(account)}
            value={member.role}
            disabled={busy}
            className="w-36"
            data-testid="member-role"
            onChange={(event) => onRole(event.target.value as ProjectRole)}
          >
            {ROLES.map((role) => (
              <option key={role} value={role}>
                {messages.projects.roles[role]}
              </option>
            ))}
          </NativeSelect>
          <Button
            size="sm"
            variant="ghost"
            disabled={busy}
            aria-label={messages.share.removeMember}
            data-testid="member-remove"
            onClick={onAsk}
          >
            <UserMinus />
          </Button>
        </div>
      )}
    </li>
  )
}

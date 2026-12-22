import { LogOut, MoreHorizontal, Pencil, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'
import { messages } from '@/messages'
import { formatDateTime, formatRelative } from '@/shared/lib/format-date'
import { cn } from '@/shared/lib/utils'
import { Badge, type BadgeTone } from '@/shared/ui/badge'
import { ConfirmDialog } from '@/shared/ui/confirm-dialog'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/shared/ui/dropdown-menu'
import { IconButton } from '@/shared/ui/icon-button'
import { ProjectNameDialog } from './ProjectNameDialog'
import { ShareDialog } from './ShareDialog'
import type { Project } from './api'
import { useDeleteProject, useLeaveProject, useRenameProject } from './queries'

const ROLE_TONE: Record<Project['role'], BadgeTone> = { owner: 'primary', editor: 'success', viewer: 'neutral' }

export type ProjectItemProps = {
  project: Project
  currentUserId: string
  /** A card of the grid, or a row of the list. */
  layout?: 'card' | 'row'
}

/**
 * One project in the dashboard, with the actions the caller's role allows (F3): an owner shares, renames and deletes;
 * an editor renames and may leave; a viewer opens and may leave. The whole item opens the project; sharing is one
 * click away, and what cannot be taken back waits in the menu.
 */
export function ProjectItem({ project, currentUserId, layout = 'card' }: ProjectItemProps) {
  const [renaming, setRenaming] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [leaving, setLeaving] = useState(false)
  const rename = useRenameProject()
  const remove = useDeleteProject()
  const leave = useLeaveProject()

  // Reopening a dialog starts clean: a message left over from a call that failed earlier is not about this one.
  const ask = (open: (value: boolean) => void, mutation: { reset: () => void }) => (next: boolean) => {
    if (next) mutation.reset()
    open(next)
  }

  const isOwner = project.role === 'owner'
  const canRename = project.role !== 'viewer'
  const row = layout === 'row'

  return (
    <li
      className={cn(
        'group relative flex gap-3 transition-colors duration-150',
        row
          ? 'hover:bg-muted/60 items-center px-3 py-2.5 first:rounded-t-lg last:rounded-b-lg'
          : 'bg-card hover:border-ring items-start rounded-lg border p-4 hover:shadow-sm',
      )}
      data-testid="project-card"
      data-project-id={project.id}
      data-role={project.role}
    >
      <span
        aria-hidden
        className="bg-accent text-accent-foreground grid size-9 shrink-0 place-items-center rounded-lg text-sm font-semibold"
      >
        {project.name.trim()[0]?.toUpperCase()}
      </span>

      <div className={cn('min-w-0 flex-1', row && 'sm:flex sm:items-center sm:gap-4')}>
        <Link
          to={`/p/${project.id}`}
          title={project.name}
          // Stretched over the item, under its buttons: one link, and a target as large as the card.
          className={cn(
            'after:absolute after:inset-0 after:rounded-lg focus-visible:outline-none focus-visible:after:ring-2',
            'focus-visible:after:ring-ring group-hover:text-primary text-sm font-medium transition-colors',
            row ? 'block truncate sm:flex-1' : 'line-clamp-2 min-h-10 break-words',
          )}
        >
          {project.name}
        </Link>
        <div className={cn('text-muted-foreground mt-1 flex items-center gap-2 text-xs', row && 'sm:mt-0 sm:w-64')}>
          <Badge tone={ROLE_TONE[project.role]} className={cn(row && 'sm:w-22 sm:justify-center')}>
            {messages.projects.roles[project.role]}
          </Badge>
          <time dateTime={project.updatedAt} title={formatDateTime(project.updatedAt)} className="truncate">
            {messages.projects.updatedAt(formatRelative(project.updatedAt))}
          </time>
        </div>
      </div>

      <div
        className={cn('relative z-10 flex shrink-0 items-center justify-end gap-0.5', row ? 'w-18' : '-mt-1 -mr-1.5')}
      >
        {isOwner && <ShareDialog project={project} currentUserId={currentUserId} iconOnly />}
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <IconButton label={messages.projects.menu(project.name)} data-testid="project-menu">
              <MoreHorizontal />
            </IconButton>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-48">
            {canRename && (
              <>
                <DropdownMenuItem data-testid="project-rename" onSelect={() => ask(setRenaming, rename)(true)}>
                  <Pencil /> {messages.projects.rename}
                </DropdownMenuItem>
                <DropdownMenuSeparator />
              </>
            )}
            {isOwner ? (
              <DropdownMenuItem
                variant="destructive"
                data-testid="project-delete"
                onSelect={() => ask(setDeleting, remove)(true)}
              >
                <Trash2 /> {messages.projects.delete}
              </DropdownMenuItem>
            ) : (
              <DropdownMenuItem
                variant="destructive"
                data-testid="project-leave"
                onSelect={() => ask(setLeaving, leave)(true)}
              >
                <LogOut /> {messages.projects.leave}
              </DropdownMenuItem>
            )}
          </DropdownMenuContent>
        </DropdownMenu>
      </div>

      <ProjectNameDialog
        // The form starts from the name it is mounted with: a rename that arrived meanwhile is a new start.
        key={project.name}
        open={renaming}
        onOpenChange={ask(setRenaming, rename)}
        title={messages.projects.renameTitle}
        submitLabel={messages.projects.save}
        pendingLabel={messages.projects.saving}
        defaultName={project.name}
        pending={rename.isPending}
        error={rename.error}
        testId="rename-project"
        onSubmit={(name) =>
          rename.mutate(
            { projectId: project.id, name },
            {
              onSuccess: () => {
                setRenaming(false)
                toast.success(messages.projects.renamed)
              },
            },
          )
        }
      />

      <ConfirmDialog
        open={deleting}
        onOpenChange={ask(setDeleting, remove)}
        title={messages.projects.deleteTitle}
        description={messages.projects.deleteDescription(project.name)}
        confirmLabel={messages.projects.deleteConfirm}
        pendingLabel={messages.projects.deleting}
        pending={remove.isPending}
        error={remove.error}
        testId="confirm-delete-project"
        onConfirm={() =>
          remove.mutate(project.id, {
            onSuccess: () => {
              setDeleting(false)
              toast.success(messages.projects.deleted)
            },
          })
        }
      />

      <ConfirmDialog
        open={leaving}
        onOpenChange={ask(setLeaving, leave)}
        title={messages.projects.leaveTitle}
        description={messages.projects.leaveDescription(project.name)}
        confirmLabel={messages.projects.leaveConfirm}
        pendingLabel={messages.projects.leaving}
        pending={leave.isPending}
        error={leave.error}
        testId="confirm-leave-project"
        onConfirm={() =>
          leave.mutate(
            { projectId: project.id, userId: currentUserId },
            {
              onSuccess: () => {
                setLeaving(false)
                toast.success(messages.projects.left)
              },
            },
          )
        }
      />
    </li>
  )
}

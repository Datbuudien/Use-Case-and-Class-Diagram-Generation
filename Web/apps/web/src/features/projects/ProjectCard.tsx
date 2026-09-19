import { LogOut, Pencil, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'
import { messages } from '@/messages/vi'
import { formatDateTime } from '@/shared/lib/format-date'
import { Button } from '@/shared/ui/button'
import { ConfirmDialog } from './ConfirmDialog'
import { ProjectNameDialog } from './ProjectNameDialog'
import { ShareDialog } from './ShareDialog'
import type { Project } from './api'
import { useDeleteProject, useLeaveProject, useRenameProject } from './queries'

/**
 * One project in the dashboard, with the actions the caller's role allows (F3):
 * an owner shares, renames and deletes; an editor renames and may leave; a viewer opens and may leave.
 */
export function ProjectCard({ project, currentUserId }: { project: Project; currentUserId: string }) {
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

  return (
    <li className="rounded-md border" data-testid="project-card" data-project-id={project.id} data-role={project.role}>
      <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3">
        <Link
          to={`/p/${project.id}`}
          className="hover:text-primary focus-visible:ring-ring min-w-0 flex-1 rounded-sm focus-visible:ring-2 focus-visible:outline-none"
        >
          <span className="block truncate font-medium">{project.name}</span>
          <span className="text-muted-foreground block text-xs">
            {messages.projects.roles[project.role]} · {messages.projects.updatedAt(formatDateTime(project.updatedAt))}
          </span>
        </Link>

        <div className="flex shrink-0 items-center gap-1">
          {isOwner && <ShareDialog project={project} currentUserId={currentUserId} />}
          {canRename && (
            <Button
              variant="ghost"
              size="sm"
              data-testid="project-rename"
              onClick={() => ask(setRenaming, rename)(true)}
            >
              <Pencil /> {messages.projects.rename}
            </Button>
          )}
          {isOwner ? (
            <Button
              variant="ghost"
              size="sm"
              data-testid="project-delete"
              onClick={() => ask(setDeleting, remove)(true)}
            >
              <Trash2 /> {messages.projects.delete}
            </Button>
          ) : (
            <Button variant="ghost" size="sm" data-testid="project-leave" onClick={() => ask(setLeaving, leave)(true)}>
              <LogOut /> {messages.projects.leave}
            </Button>
          )}
        </div>
      </div>

      <ProjectNameDialog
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

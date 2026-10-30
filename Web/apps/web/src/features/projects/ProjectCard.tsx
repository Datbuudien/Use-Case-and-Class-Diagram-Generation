import { LogOut, Pencil, Trash2, Workflow } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'
import { messages } from '@/messages/vi'
import { formatDateTime } from '@/shared/lib/format-date'
import { cn } from '@/shared/lib/utils'
import { Button } from '@/shared/ui/button'
import { ConfirmDialog } from './ConfirmDialog'
import { ProjectNameDialog } from './ProjectNameDialog'
import { ShareDialog } from './ShareDialog'
import type { Project } from './api'
import { useDeleteProject, useLeaveProject, useRenameProject } from './queries'

const ROLE_TONE: Record<Project['role'], string> = {
  owner: 'bg-brand-50 text-brand-800 dark:bg-brand-900/40 dark:text-brand-200',
  editor: 'bg-emerald-50 text-emerald-800 dark:bg-emerald-900/30 dark:text-emerald-200',
  viewer: 'bg-muted text-muted-foreground',
}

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
    <li
      className="group bg-card hover:border-brand-300 dark:hover:border-brand-700 flex flex-col overflow-hidden rounded-xl border shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:shadow-md"
      data-testid="project-card"
      data-project-id={project.id}
      data-role={project.role}
    >
      <Link
        to={`/p/${project.id}`}
        className="focus-visible:ring-ring flex min-w-0 flex-1 flex-col focus-visible:ring-2 focus-visible:outline-none focus-visible:ring-inset"
      >
        <span
          aria-hidden
          className="bg-accent/60 relative grid h-20 place-items-center border-b"
          style={{
            backgroundImage:
              'linear-gradient(var(--uml-grid) 1px, transparent 1px), linear-gradient(90deg, var(--uml-grid) 1px, transparent 1px)',
            backgroundSize: '20px 20px',
          }}
        >
          <span className="bg-card text-brand-700 dark:text-brand-300 grid size-10 place-items-center rounded-xl border shadow-sm transition-transform duration-200 group-hover:scale-105">
            <Workflow className="size-5" />
          </span>
        </span>
        <span className="flex flex-col gap-1 px-4 pt-3 pb-2">
          <span className="group-hover:text-primary block truncate font-semibold transition-colors">
            {project.name}
          </span>
          <span className="text-muted-foreground flex flex-wrap items-center gap-x-2 gap-y-1 text-xs">
            <span className={cn('rounded-full px-2 py-0.5 font-medium', ROLE_TONE[project.role])}>
              {messages.projects.roles[project.role]}
            </span>
            {messages.projects.updatedAt(formatDateTime(project.updatedAt))}
          </span>
        </span>
      </Link>

      <div className="flex flex-wrap items-center gap-1 border-t px-2 py-1.5">
        {isOwner && <ShareDialog project={project} currentUserId={currentUserId} />}
        {canRename && (
          <Button variant="ghost" size="sm" data-testid="project-rename" onClick={() => ask(setRenaming, rename)(true)}>
            <Pencil /> {messages.projects.rename}
          </Button>
        )}
        {isOwner ? (
          <Button
            variant="ghost"
            size="sm"
            className="hover:text-destructive ml-auto"
            data-testid="project-delete"
            onClick={() => ask(setDeleting, remove)(true)}
          >
            <Trash2 /> {messages.projects.delete}
          </Button>
        ) : (
          <Button
            variant="ghost"
            size="sm"
            className="ml-auto"
            data-testid="project-leave"
            onClick={() => ask(setLeaving, leave)(true)}
          >
            <LogOut /> {messages.projects.leave}
          </Button>
        )}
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

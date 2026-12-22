import { CircleAlert, FolderPlus, Plus, RotateCw } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'
import { AppHeader } from '@/app/AppHeader'
import { useSession } from '@/features/auth'
import {
  ProjectCard,
  ProjectNameDialog,
  ownedBy,
  sharedWith,
  useCreateProject,
  useProjects,
  type Project,
} from '@/features/projects'
import { messages } from '@/messages'
import { errorMessage } from '@/shared/api/error-message'
import { Button } from '@/shared/ui/button'

/** The dashboard: everything the account can open, and the ways to make, share and drop a project (F3, F4). */
export function ProjectsPage() {
  const session = useSession()
  const projects = useProjects()
  const [creating, setCreating] = useState(false)
  const create = useCreateProject()
  const navigate = useNavigate()
  const currentUserId = session.data?.id ?? ''

  return (
    <div className="min-h-svh">
      <AppHeader />

      <main className="mx-auto grid max-w-6xl gap-8 px-4 py-8 sm:px-6">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="grid gap-1">
            <h1 className="text-2xl font-semibold tracking-tight">{messages.projects.title}</h1>
            <p className="text-muted-foreground text-sm">{messages.projects.subtitle}</p>
          </div>
          <ProjectNameDialog
            open={creating}
            // Reopening starts clean: the message from a call that failed earlier is not about this attempt.
            onOpenChange={(next) => {
              if (next) create.reset()
              setCreating(next)
            }}
            title={messages.projects.createTitle}
            submitLabel={messages.projects.create}
            pendingLabel={messages.projects.creating}
            pending={create.isPending}
            error={create.error}
            testId="create-project"
            trigger={
              <Button data-testid="project-create" className="shadow-sm">
                <Plus /> {messages.projects.create}
              </Button>
            }
            onSubmit={(name) =>
              create.mutate(name, {
                // A new project is empty and its owner wants to draw in it, so it opens straight away.
                onSuccess: async (project) => {
                  setCreating(false)
                  toast.success(messages.projects.created(project.name))
                  await navigate(`/p/${project.id}`)
                },
              })
            }
          />
        </div>

        {projects.isPending && <ProjectsLoading />}

        {projects.isError && (
          <div
            role="alert"
            className="border-destructive/30 bg-destructive/5 flex flex-wrap items-center justify-between gap-3 rounded-xl border px-4 py-3"
          >
            <p className="text-destructive flex items-center gap-2 text-sm">
              <CircleAlert className="size-4 shrink-0" aria-hidden />
              {errorMessage(projects.error)}
            </p>
            <Button variant="outline" size="sm" onClick={() => void projects.refetch()}>
              <RotateCw /> {messages.projects.retry}
            </Button>
          </div>
        )}

        {projects.data && (
          <>
            <ProjectGroup
              title={messages.projects.mine}
              projects={ownedBy(projects.data)}
              empty={messages.projects.empty}
              hint={messages.projects.emptyHint}
              emptyAction={
                <Button onClick={() => setCreating(true)} data-testid="project-create-first">
                  <Plus /> {messages.projects.createFirst}
                </Button>
              }
              currentUserId={currentUserId}
            />
            <ProjectGroup
              title={messages.projects.shared}
              projects={sharedWith(projects.data)}
              empty={messages.projects.emptyShared}
              currentUserId={currentUserId}
            />
          </>
        )}
      </main>
    </div>
  )
}

type ProjectGroupProps = {
  title: string
  projects: Project[]
  empty: string
  hint?: string
  /** What to offer when the group is empty, such as making the first project. */
  emptyAction?: ReactNode
  currentUserId: string
}

/** Card-shaped placeholders while the list loads, so the page does not jump when it arrives. */
function ProjectsLoading() {
  return (
    <div aria-busy="true" className="grid gap-3">
      <p className="sr-only">{messages.app.loading}</p>
      <div aria-hidden className="bg-muted h-3 w-24 animate-pulse rounded-full" />
      <div aria-hidden className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {[0, 1, 2].map((index) => (
          <div key={index} className="bg-card overflow-hidden rounded-xl border">
            <div className="bg-muted h-20 animate-pulse" />
            <div className="grid gap-2 p-4">
              <div className="bg-muted h-4 w-2/3 animate-pulse rounded" />
              <div className="bg-muted h-3 w-1/2 animate-pulse rounded" />
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

function ProjectGroup({ title, projects, empty, hint, emptyAction, currentUserId }: ProjectGroupProps) {
  return (
    <section className="grid gap-3">
      <div className="flex items-center gap-2">
        <h2 className="text-muted-foreground text-xs font-semibold tracking-wider uppercase">{title}</h2>
        <span className="bg-muted text-muted-foreground rounded-full px-2 py-0.5 text-[11px] font-medium">
          {projects.length}
        </span>
      </div>
      {projects.length === 0 ? (
        <div className="bg-card/50 grid justify-items-center gap-2 rounded-xl border border-dashed px-6 py-10 text-center">
          {emptyAction !== undefined && (
            <span className="bg-accent text-accent-foreground mb-1 grid size-12 place-items-center rounded-2xl">
              <FolderPlus className="size-6" aria-hidden />
            </span>
          )}
          <p className="text-sm font-medium">{empty}</p>
          {hint !== undefined && <p className="text-muted-foreground max-w-sm text-sm">{hint}</p>}
          {emptyAction !== undefined && <div className="mt-2">{emptyAction}</div>}
        </div>
      ) : (
        <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {projects.map((project) => (
            <ProjectCard key={project.id} project={project} currentUserId={currentUserId} />
          ))}
        </ul>
      )}
    </section>
  )
}

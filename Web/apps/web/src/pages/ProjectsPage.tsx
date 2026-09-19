import { Plus } from 'lucide-react'
import { useState } from 'react'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'
import { useSession, useSignOut } from '@/features/auth'
import {
  ProjectCard,
  ProjectNameDialog,
  ownedBy,
  sharedWith,
  useCreateProject,
  useProjects,
  type Project,
} from '@/features/projects'
import { messages } from '@/messages/vi'
import { errorMessage } from '@/shared/api/error-message'
import { Button } from '@/shared/ui/button'

/** The dashboard: everything the account can open, and the ways to make, share and drop a project (F3, F4). */
export function ProjectsPage() {
  const session = useSession()
  const projects = useProjects()
  const signOut = useSignOut()
  const [creating, setCreating] = useState(false)
  const create = useCreateProject()
  const navigate = useNavigate()
  const currentUserId = session.data?.id ?? ''

  return (
    <div className="min-h-svh">
      <header className="flex items-center justify-between gap-4 border-b px-6 py-3">
        <span className="font-semibold">{messages.app.title}</span>
        <div className="flex items-center gap-3">
          <span className="text-muted-foreground text-sm">{session.data?.displayName}</span>
          <Button variant="outline" size="sm" onClick={() => signOut.mutate()} disabled={signOut.isPending}>
            {messages.auth.signOut}
          </Button>
        </div>
      </header>

      <main className="mx-auto grid max-w-3xl gap-8 p-6">
        <div className="flex items-center justify-between gap-4">
          <h1 className="text-xl font-semibold">{messages.projects.title}</h1>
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
              <Button size="sm" data-testid="project-create">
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

        {projects.isPending && <p className="text-muted-foreground">{messages.app.loading}</p>}

        {projects.isError && (
          <div role="alert" className="grid justify-items-start gap-2">
            <p className="text-destructive">{errorMessage(projects.error)}</p>
            <Button variant="outline" size="sm" onClick={() => void projects.refetch()}>
              {messages.projects.retry}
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
  currentUserId: string
}

function ProjectGroup({ title, projects, empty, hint, currentUserId }: ProjectGroupProps) {
  return (
    <section className="grid gap-3">
      <h2 className="text-muted-foreground text-sm font-medium tracking-wide uppercase">{title}</h2>
      {projects.length === 0 ? (
        <div className="grid gap-1">
          <p className="text-muted-foreground text-sm">{empty}</p>
          {hint !== undefined && <p className="text-muted-foreground text-sm">{hint}</p>}
        </div>
      ) : (
        <ul className="grid gap-2">
          {projects.map((project) => (
            <ProjectCard key={project.id} project={project} currentUserId={currentUserId} />
          ))}
        </ul>
      )}
    </section>
  )
}

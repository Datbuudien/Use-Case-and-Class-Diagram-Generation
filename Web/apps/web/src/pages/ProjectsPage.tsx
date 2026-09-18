import { Link } from 'react-router'
import { useSession, useSignOut } from '@/features/auth'
import { ownedBy, sharedWith, useProjects } from '@/features/projects/queries'
import type { Project } from '@/features/projects/api'
import { messages } from '@/messages/vi'
import { errorMessage } from '@/shared/api/error-message'
import { Button } from '@/shared/ui/button'

export function ProjectsPage() {
  const session = useSession()
  const projects = useProjects()
  const signOut = useSignOut()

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
        <h1 className="text-xl font-semibold">{messages.projects.title}</h1>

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
            />
            <ProjectGroup
              title={messages.projects.shared}
              projects={sharedWith(projects.data)}
              empty={messages.projects.emptyShared}
            />
          </>
        )}
      </main>
    </div>
  )
}

function ProjectGroup({ title, projects, empty }: { title: string; projects: Project[]; empty: string }) {
  return (
    <section className="grid gap-3">
      <h2 className="text-muted-foreground text-sm font-medium tracking-wide uppercase">{title}</h2>
      {projects.length === 0 ? (
        <p className="text-muted-foreground text-sm">{empty}</p>
      ) : (
        <ul className="grid gap-2">
          {projects.map((project) => (
            <li key={project.id}>
              <Link
                to={`/p/${project.id}`}
                className="hover:bg-accent focus-visible:ring-ring flex items-baseline justify-between gap-4 rounded-md border px-4 py-3 focus-visible:ring-2 focus-visible:outline-none"
              >
                <span className="font-medium">{project.name}</span>
                <span className="text-muted-foreground shrink-0 text-xs">
                  {messages.projects.roles[project.role]} · {messages.projects.updatedAt(formatDate(project.updatedAt))}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

const dateFormat = new Intl.DateTimeFormat('vi-VN', { dateStyle: 'short', timeStyle: 'short' })

const formatDate = (iso: string) => dateFormat.format(new Date(iso))

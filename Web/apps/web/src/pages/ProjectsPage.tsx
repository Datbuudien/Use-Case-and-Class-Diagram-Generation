import { FolderPlus, LayoutGrid, List, Plus, Search, SearchX, Users, X } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'
import { AppShell } from '@/app/AppShell'
import { useSession } from '@/features/auth'
import {
  ProjectItem,
  ProjectNameDialog,
  arrangeProjects,
  ownedBy,
  sharedWith,
  useCreateProject,
  useProjects,
  type Project,
  type ProjectSort,
} from '@/features/projects'
import { messages } from '@/messages'
import { errorMessage } from '@/shared/api/error-message'
import { useStoredFlag } from '@/shared/lib/use-stored-flag'
import { cn } from '@/shared/lib/utils'
import { Button } from '@/shared/ui/button'
import { Input } from '@/shared/ui/input'
import { NativeSelect } from '@/shared/ui/native-select'
import { PageHeader } from '@/shared/ui/page-header'
import { Segmented } from '@/shared/ui/segmented'
import { Skeleton } from '@/shared/ui/skeleton'
import { EmptyState, ErrorState } from '@/shared/ui/state-view'

const SORTS: ProjectSort[] = ['updated', 'created', 'name']

type Scope = 'all' | 'mine' | 'shared'

/** The dashboard: everything the account can open, and the ways to find, make, share and drop a project (F3, F4). */
export function ProjectsPage() {
  const session = useSession()
  const projects = useProjects()
  const [creating, setCreating] = useState(false)
  const create = useCreateProject()
  const navigate = useNavigate()

  return (
    <AppShell wide>
      <div className="grid grid-cols-[minmax(0,1fr)] gap-7 [&_h1]:text-2xl sm:[&_h1]:text-[1.75rem]">
        <PageHeader title={messages.projects.title} description={messages.projects.subtitle}>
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
              <Button data-testid="project-create" size="lg">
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
        </PageHeader>

        {projects.isPending && <ProjectsLoading />}
        {projects.isError && (
          <ErrorState
            title={messages.projects.loadFailed}
            description={errorMessage(projects.error)}
            retryLabel={messages.projects.retry}
            onRetry={() => void projects.refetch()}
          />
        )}
        {projects.data && (
          <ProjectBrowser
            projects={projects.data}
            currentUserId={session.data?.id ?? ''}
            onCreate={() => setCreating(true)}
          />
        )}
      </div>
    </AppShell>
  )
}

/** The list with its search, filter, order and two ways to show it; all of it works on what is already loaded. */
function ProjectBrowser({
  projects,
  currentUserId,
  onCreate,
}: {
  projects: Project[]
  currentUserId: string
  onCreate: () => void
}) {
  const [query, setQuery] = useState('')
  const [scope, setScope] = useState<Scope>('all')
  const [sort, setSort] = useState<ProjectSort>('updated')
  const [asList, setAsList] = useStoredFlag('uml-projects-list', false)

  const visible = scope === 'mine' ? ownedBy(projects) : scope === 'shared' ? sharedWith(projects) : projects
  const found = arrangeProjects(visible, query, sort)
  const mine = ownedBy(found)
  const shared = sharedWith(found)
  const searching = query.trim() !== ''

  return (
    <>
      {projects.length > 0 && (
        <div className="flex flex-wrap items-center gap-3 border-b pb-5">
          <div className="relative w-full sm:min-w-52 sm:flex-1 sm:max-w-sm">
            <Search aria-hidden className="text-muted-foreground pointer-events-none absolute top-2 left-2.5 size-4" />
            <Input
              type="text"
              role="searchbox"
              aria-label={messages.projects.search}
              placeholder={messages.projects.search}
              value={query}
              data-testid="project-search"
              className="px-8"
              onChange={(event) => setQuery(event.target.value)}
              onKeyDown={(event) => event.key === 'Escape' && setQuery('')}
            />
            {query !== '' && (
              <Button
                variant="ghost"
                size="icon-xs"
                aria-label={messages.projects.clearSearch}
                className="absolute top-1 right-1"
                onClick={() => setQuery('')}
              >
                <X />
              </Button>
            )}
          </div>
          <Segmented
            label={messages.projects.filter}
            value={scope}
            onChange={setScope}
            options={[
              { value: 'all', label: messages.projects.filterAll },
              { value: 'mine', label: messages.projects.filterMine },
              { value: 'shared', label: messages.projects.filterShared },
            ]}
          />
          <div className="flex items-center gap-2 sm:ml-auto">
            <div className="w-40">
              <NativeSelect
                aria-label={messages.projects.sort}
                value={sort}
                data-testid="project-sort"
                onChange={(event) => setSort(event.target.value as ProjectSort)}
              >
                {SORTS.map((option) => (
                  <option key={option} value={option}>
                    {messages.projects.sorts[option]}
                  </option>
                ))}
              </NativeSelect>
            </div>
            <Segmented
              label={messages.projects.view}
              value={asList ? 'list' : 'grid'}
              onChange={(view) => setAsList(view === 'list')}
              options={[
                { value: 'grid', label: messages.projects.viewGrid, icon: LayoutGrid, iconOnly: true },
                { value: 'list', label: messages.projects.viewList, icon: List, iconOnly: true },
              ]}
            />
          </div>
        </div>
      )}

      {searching && found.length === 0 ? (
        <EmptyState icon={SearchX} title={messages.projects.noMatch(query.trim())}>
          <Button variant="outline" onClick={() => setQuery('')}>
            {messages.projects.clearSearch}
          </Button>
        </EmptyState>
      ) : (
        <div className="grid grid-cols-[minmax(0,1fr)] gap-8">
          {/* While searching, a group without a match is left out rather than called empty. */}
          {scope !== 'shared' && !(searching && mine.length === 0) && (
            <ProjectGroup title={messages.projects.mine} projects={mine} asList={asList} currentUserId={currentUserId}>
              <EmptyState icon={FolderPlus} title={messages.projects.empty} description={messages.projects.emptyHint}>
                <Button onClick={onCreate} data-testid="project-create-first">
                  <Plus /> {messages.projects.createFirst}
                </Button>
              </EmptyState>
            </ProjectGroup>
          )}
          {scope !== 'mine' && (shared.length > 0 || scope === 'shared' || projects.length === 0) && (
            <ProjectGroup
              title={messages.projects.shared}
              projects={shared}
              asList={asList}
              currentUserId={currentUserId}
            >
              <p className="text-muted-foreground flex items-center gap-3 rounded-xl border border-dashed p-5 text-sm">
                <Users aria-hidden className="size-5 shrink-0" />
                {messages.projects.emptyShared}
              </p>
            </ProjectGroup>
          )}
        </div>
      )}
    </>
  )
}

type ProjectGroupProps = {
  title: string
  projects: Project[]
  asList: boolean
  currentUserId: string
  /** What to show when the group has no project. */
  children: ReactNode
}

function ProjectGroup({ title, projects, asList, currentUserId, children }: ProjectGroupProps) {
  return (
    <section className="grid grid-cols-[minmax(0,1fr)] gap-3">
      <div className="flex items-center gap-2">
        <h2 className="text-base font-semibold">{title}</h2>
        <span className="bg-muted text-muted-foreground rounded-md px-2 py-0.5 text-xs tabular-nums">
          {projects.length}
        </span>
      </div>
      {projects.length === 0 ? (
        children
      ) : (
        <ul
          className={cn(
            asList
              ? 'bg-card flex flex-col divide-y rounded-lg border'
              : 'grid gap-5 grid-cols-[repeat(auto-fill,minmax(min(100%,18rem),1fr))]',
          )}
        >
          {projects.map((project) => (
            <ProjectItem
              key={project.id}
              project={project}
              currentUserId={currentUserId}
              layout={asList ? 'row' : 'card'}
            />
          ))}
        </ul>
      )}
    </section>
  )
}

/** Card-shaped placeholders while the list loads, so the page does not jump when it arrives. */
function ProjectsLoading() {
  return (
    <div aria-busy="true" className="grid gap-3">
      <p className="sr-only">{messages.app.loading}</p>
      <Skeleton className="h-8 w-full max-w-xs" />
      <div aria-hidden className="mt-3 grid gap-5 grid-cols-[repeat(auto-fill,minmax(min(100%,18rem),1fr))]">
        {[0, 1, 2, 3, 4, 5].map((index) => (
          <div key={index} className="bg-card flex h-56 flex-col gap-3 rounded-xl border p-4">
            <Skeleton className="h-32" />
            <div className="grid flex-1 content-start gap-2">
              <Skeleton className="h-4 w-2/3" />
              <Skeleton className="h-3 w-1/2" />
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

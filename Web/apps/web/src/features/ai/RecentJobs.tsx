import { Sparkles } from 'lucide-react'
import { Link } from 'react-router'
import { useProjects } from '@/features/projects'
import { messages } from '@/messages'
import { formatDateTime } from '@/shared/lib/format-date'
import { Badge, type BadgeTone } from '@/shared/ui/badge'
import { EmptyState, ErrorState, LoadingState } from '@/shared/ui/state-view'
import { Table } from '@/shared/ui/table'
import type { JobSummary } from './api'
import { useMyJobs } from './queries'

const text = messages.ai.recent
const history = messages.ai.history

const STATUS_TONE: Record<JobSummary['status'], BadgeTone> = {
  queued: 'primary',
  running: 'primary',
  succeeded: 'success',
  failed: 'danger',
  cancelled: 'neutral',
}

/** Jobs shown on the usage page; the project panels page through the rest. */
export const RECENT_JOBS = 20

/**
 * The user's own AI jobs across every project, newest first, for the usage page. A project the user can no longer
 * open (deleted, or their access removed) keeps its jobs here without a link.
 */
export function RecentJobs() {
  const jobs = useMyJobs(RECENT_JOBS)
  const projects = useProjects()
  const names = new Map(projects.data?.map((project) => [project.id, project.name]))

  return (
    <section
      aria-label={text.title}
      className="bg-card flex flex-col gap-4 rounded-lg border p-4 sm:p-5"
      data-testid="recent-jobs"
    >
      <div className="flex flex-col gap-0.5">
        <h2 className="text-sm font-semibold">{text.title}</h2>
        <p className="text-muted-foreground text-xs">{text.description}</p>
      </div>
      {jobs.isPending ? (
        <LoadingState label={messages.app.loading} />
      ) : jobs.isError ? (
        <ErrorState
          compact
          title={text.loadFailed}
          retryLabel={messages.stats.retry}
          onRetry={() => void jobs.refetch()}
        />
      ) : jobs.data.items.length === 0 ? (
        <EmptyState compact icon={Sparkles} title={text.empty} />
      ) : (
        <Table>
          <thead>
            <tr>
              <th>{text.columns.time}</th>
              <th>{text.columns.project}</th>
              <th>{text.columns.task}</th>
              <th>{text.columns.status}</th>
              <th>{text.columns.prompt}</th>
            </tr>
          </thead>
          <tbody>
            {jobs.data.items.map((job) => {
              const name = names.get(job.projectId)
              return (
                <tr key={job.id} data-testid="recent-job" data-status={job.status} data-task={job.task}>
                  <td className="whitespace-nowrap tabular-nums">{formatDateTime(job.createdAt)}</td>
                  <td className="min-w-40">
                    {name === undefined ? (
                      <span className="text-muted-foreground">{text.unknownProject}</span>
                    ) : (
                      <Link
                        to={`/p/${job.projectId}`}
                        className="hover:text-primary font-medium underline-offset-4 hover:underline"
                      >
                        {name}
                      </Link>
                    )}
                  </td>
                  <td className="whitespace-nowrap">{history.tasks[job.task]}</td>
                  <td>
                    <Badge tone={STATUS_TONE[job.status]}>{history.statuses[job.status]}</Badge>
                  </td>
                  <td className="text-muted-foreground max-w-80 min-w-56">
                    <span className="line-clamp-2 break-words">{job.prompt}</span>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </Table>
      )}
    </section>
  )
}

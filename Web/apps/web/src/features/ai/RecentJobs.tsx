import { Link } from 'react-router'
import { useProjects } from '@/features/projects'
import { messages } from '@/messages/vi'
import { formatDateTime } from '@/shared/lib/format-date'
import { useMyJobs } from './queries'

const text = messages.ai.recent
const history = messages.ai.history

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
    <section aria-label={text.title} className="flex flex-col gap-3 rounded-xl border p-4" data-testid="recent-jobs">
      <div className="flex flex-col gap-0.5">
        <h2 className="text-sm font-semibold">{text.title}</h2>
        <p className="text-muted-foreground text-xs">{text.description}</p>
      </div>
      {jobs.isPending ? (
        <p className="text-muted-foreground text-sm">{messages.app.loading}</p>
      ) : jobs.isError ? (
        <p className="text-destructive text-sm">{text.loadFailed}</p>
      ) : jobs.data.items.length === 0 ? (
        <p className="text-muted-foreground text-sm">{text.empty}</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-xs [&_td]:border-t [&_td]:px-2 [&_td]:py-1.5 [&_td]:align-top [&_th]:px-2 [&_th]:py-1.5 [&_th]:font-medium [&_th]:text-muted-foreground">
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
                    <td>
                      {name === undefined ? (
                        <span className="text-muted-foreground">{text.unknownProject}</span>
                      ) : (
                        <Link to={`/p/${job.projectId}`} className="underline-offset-4 hover:underline">
                          {name}
                        </Link>
                      )}
                    </td>
                    <td className="whitespace-nowrap">{history.tasks[job.task]}</td>
                    <td className="whitespace-nowrap">{history.statuses[job.status]}</td>
                    <td className="text-muted-foreground max-w-80">
                      <span className="line-clamp-2 break-words">{job.prompt}</span>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

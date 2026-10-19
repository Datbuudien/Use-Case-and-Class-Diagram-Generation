import { ChevronDown, ChevronRight } from 'lucide-react'
import { useState } from 'react'
import { messages } from '@/messages/vi'
import { formatTime } from '@/shared/lib/format-date'
import { Button } from '@/shared/ui/button'
import { JobDetailsLoader } from './JobDetails'
import { useMyProjectJobs } from './queries'

/** Jobs listed at first, and added by each "show more"; the service serves at most 100 per page. */
export const HISTORY_PAGE = 10
const MAX_SIZE = 100

const history = messages.ai.history

/**
 * The user's own AI jobs in this project, newest first — failed and cancelled ones too, which never reach the
 * document's AI log. Opening one shows its details from the AI service.
 */
export function JobHistory({ projectId }: { projectId: string }) {
  const [size, setSize] = useState(HISTORY_PAGE)
  const [openId, setOpenId] = useState<string | null>(null)
  const jobs = useMyProjectJobs(projectId, size)

  return (
    <section aria-label={history.title} className="flex shrink-0 flex-col gap-2" data-testid="ai-history">
      <h3 className="text-xs font-semibold">{history.title}</h3>
      {jobs.isPending ? (
        <p className="text-muted-foreground text-xs">{history.loading}</p>
      ) : jobs.isError ? (
        <p className="text-destructive text-xs">{history.loadFailed}</p>
      ) : jobs.data.items.length === 0 ? (
        <p className="text-muted-foreground text-xs">{history.empty}</p>
      ) : (
        <ol className="flex flex-col gap-2">
          {jobs.data.items.map((job) => {
            const open = openId === job.id
            return (
              <li key={job.id} className="rounded-md border p-2" data-testid="ai-job" data-status={job.status}>
                <button
                  type="button"
                  className="flex w-full items-start gap-1 text-left"
                  aria-expanded={open}
                  aria-label={`${open ? history.hideDetails : history.showDetails}: ${history.tasks[job.task]}`}
                  data-testid="ai-job-toggle"
                  onClick={() => setOpenId(open ? null : job.id)}
                >
                  {open ? (
                    <ChevronDown className="mt-0.5 size-3.5 shrink-0" aria-hidden />
                  ) : (
                    <ChevronRight className="mt-0.5 size-3.5 shrink-0" aria-hidden />
                  )}
                  <span className="flex min-w-0 flex-col gap-0.5">
                    <span className="text-xs">
                      {history.tasks[job.task]} · {history.statuses[job.status]}
                    </span>
                    <span className="text-muted-foreground text-[11px]">{formatTime(job.createdAt)}</span>
                    <span className="text-muted-foreground line-clamp-2 text-[11px] break-words">{job.prompt}</span>
                  </span>
                </button>
                {open && (
                  <div className="mt-2 border-t pt-2">
                    <JobDetailsLoader jobId={job.id} />
                  </div>
                )}
              </li>
            )
          })}
        </ol>
      )}
      {jobs.data && jobs.data.total > jobs.data.items.length && size < MAX_SIZE && (
        <Button
          variant="link"
          size="sm"
          className="h-auto self-start p-0 text-xs"
          data-testid="ai-history-more"
          disabled={jobs.isFetching}
          onClick={() => setSize(Math.min(size + HISTORY_PAGE, MAX_SIZE))}
        >
          {history.more}
        </Button>
      )}
    </section>
  )
}

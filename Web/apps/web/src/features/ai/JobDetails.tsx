import { Loader2 } from 'lucide-react'
import type { ReactNode } from 'react'
import { messages } from '@/messages/vi'
import type { JobDetail, LintIssue } from './api'
import { changeSummary, digestJob, formatCount, formatLatency } from './job-details'
import { useJobDetail } from './queries'
import { jobProblem } from './use-ai-job'

const history = messages.ai.history

function stageText(job: JobDetail): string | null {
  const stages = messages.ai.stages
  if (job.stage === 'repairing') {
    // The stage is reported before the repair call is made: the round under way is one past the last recorded.
    const last = job.steps.reduce((max, step) => Math.max(max, step.attempt), 0)
    return stages.repairing(last + 1)
  }
  const label = (stages as Record<string, unknown>)[job.stage]
  return typeof label === 'string' ? label : null
}

function Row({ label, children, testId }: { label: string; children: ReactNode; testId: string }) {
  return (
    <>
      <dt className="text-muted-foreground">{label}</dt>
      <dd data-testid={testId}>{children}</dd>
    </>
  )
}

function Issues({ issues, testId }: { issues: LintIssue[]; testId: string }) {
  return (
    <ul className="flex flex-col gap-0.5">
      {issues.map((issue, index) => (
        <li
          key={`${issue.code}:${issue.path}:${index}`}
          data-testid={testId}
          data-code={issue.code}
          className="break-words"
        >
          <code className="bg-muted rounded px-1">{issue.code}</code>
          {issue.path && <span className="text-muted-foreground"> {issue.path}</span>}
          {issue.message && <span> — {issue.message}</span>}
        </li>
      ))}
    </ul>
  )
}

/**
 * Everything the service recorded about one of the user's AI jobs: attempts per diagram, the lint errors sent back
 * to the model, whether LiteLLM fell back, model time and tokens, and — for a job that wrote into the document — what
 * changed, in sentences built from the stored change set.
 */
export function JobDetails({ job }: { job: JobDetail }) {
  const digest = digestJob(job)
  const active = job.status === 'queued' || job.status === 'running'
  const summary = changeSummary(digest.counts)

  return (
    <div className="flex flex-col gap-2 text-[11px]" data-testid="job-details" data-status={job.status}>
      {active && (
        <p role="status" className="flex items-center gap-1.5" data-testid="job-running">
          <Loader2 className="size-3.5 animate-spin" aria-hidden />
          {stageText(job) ?? history.running}
        </p>
      )}
      {job.status === 'failed' && job.error && (
        <p className="text-destructive" data-testid="job-error" data-code={job.error.code}>
          {jobProblem(job.error)}
        </p>
      )}
      <dl className="grid grid-cols-[auto_1fr] gap-x-2 gap-y-1">
        <Row label={history.attempts} testId="job-attempts">
          {digest.attempts.length === 0 ? (
            history.noCalls
          ) : (
            <ul>
              {digest.attempts.map((entry) => (
                <li
                  key={entry.step}
                  data-testid="job-attempt"
                  data-step={entry.step}
                  data-calls={entry.calls}
                  data-repairs={entry.repairRounds}
                >
                  {history.steps[entry.step]}: {history.attemptsOf(entry.calls, entry.repairRounds)}
                </li>
              ))}
            </ul>
          )}
        </Row>
        <Row label={history.fallback} testId="job-fallback">
          <span data-used={digest.fallbackModels.length > 0}>
            {digest.fallbackModels.length > 0
              ? history.fallbackUsed(digest.fallbackModels.join(', '))
              : history.fallbackNotUsed}
          </span>
        </Row>
        {digest.models.length > 0 && (
          <Row label={history.models} testId="job-models">
            <span className="break-all">{digest.models.join(', ')}</span>
          </Row>
        )}
        <Row label={history.latency} testId="job-latency">
          {formatLatency(digest.latencyMs)}
        </Row>
        <Row label={history.tokens} testId="job-tokens">
          {history.tokensValue(formatCount(digest.tokensIn), formatCount(digest.tokensOut))}
        </Row>
      </dl>
      {digest.repairs.length > 0 && (
        <section aria-label={history.repairErrors} className="flex flex-col gap-1">
          <h4 className="font-medium">{history.repairErrors}</h4>
          <ol className="flex flex-col gap-1.5">
            {digest.repairs.map((round) => (
              <li key={round.seq} data-testid="job-repair" data-step={round.step} data-attempt={round.attempt}>
                <p className="text-muted-foreground">
                  {history.attemptLabel(history.steps[round.step], round.attempt)}
                </p>
                <Issues issues={round.errors} testId="job-repair-error" />
              </li>
            ))}
          </ol>
        </section>
      )}
      {digest.remainingErrors.length > 0 && (
        <section aria-label={history.remainingErrors} className="flex flex-col gap-1">
          <h4 className="font-medium">{history.remainingErrors}</h4>
          <Issues issues={digest.remainingErrors} testId="job-remaining-error" />
        </section>
      )}
      {digest.warnings.length > 0 && (
        <section aria-label={history.warnings(digest.warnings.length)} className="flex flex-col gap-1">
          <h4 className="font-medium" data-testid="job-warnings">
            {history.warnings(digest.warnings.length)}
          </h4>
          <Issues issues={digest.warnings} testId="job-warning" />
        </section>
      )}
      {job.status === 'succeeded' && (
        <section aria-label={history.changes} className="flex flex-col gap-1">
          <h4 className="font-medium">{history.changes}</h4>
          <p data-testid="job-change-summary">{summary ?? history.noChanges}</p>
          {digest.changeMessages.length > 0 && (
            <ul className="flex max-h-48 flex-col gap-0.5 overflow-y-auto">
              {digest.changeMessages.map((text, index) => (
                <li key={index} data-testid="job-change">
                  {text}
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
    </div>
  )
}

/** The details of one job, fetched when its history entry is opened and kept fresh while it runs. */
export function JobDetailsLoader({ jobId }: { jobId: string }) {
  const detail = useJobDetail(jobId)
  if (detail.isPending) return <p className="text-muted-foreground text-[11px]">{history.loading}</p>
  if (detail.isError) return <p className="text-destructive text-[11px]">{history.detailsFailed}</p>
  return <JobDetails job={detail.data} />
}

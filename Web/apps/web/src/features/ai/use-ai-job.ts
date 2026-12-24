import { useCallback, useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { messages } from '@/messages'
import { errorMessage } from '@/shared/api/error-message'
import { ApiError } from '@/shared/api/problem'
import { formatTime } from '@/shared/lib/format-date'
import {
  approveJob,
  cancelJob,
  createJob,
  getJob,
  type Change,
  type DiagramKind,
  type EditRequest,
  type EditStepRef,
  type GenerateRequest,
  type Job,
  type JobError,
  type Proposal,
} from './api'
import { streamJobEvents, type Stage } from './job-events'

/** `review`: the diagrams are ready and wait for the person to apply or discard them. */
export type AiRunStatus = 'idle' | 'starting' | 'running' | 'review' | 'succeeded' | 'failed' | 'cancelled'

export type AiRun = {
  status: AiRunStatus
  jobId: string | null
  stage: Stage | null
  /** Repair round in progress, while the stage is `repairing`. */
  attempt: number | null
  /** The step being worked on, while an edit message split into steps runs. */
  editStep: EditStepRef | null
  /** What went wrong, in a sentence for the user (refused request or failed job). */
  problem: string | null
  error: JobError | null
  snapshotId: string | null
  changeSet: Change[]
  /** Mild lint errors a succeeded job was applied with. */
  warningCount: number
  /** While the status is `review`: what applying would change. */
  proposal: Proposal | null
  /**
   * The server has said the job is over (or it was never created). Until then nothing may be undone on the
   * strength of this run — above all, tabs made for it must stay: the job may still write into them.
   */
  final: boolean
  /** Picked up from the history (see {@link AiJobControls.resume}): only the stored job knows its request. */
  resumed: boolean
}

const IDLE: AiRun = {
  status: 'idle',
  jobId: null,
  stage: null,
  attempt: null,
  editStep: null,
  problem: null,
  error: null,
  snapshotId: null,
  changeSet: [],
  warningCount: 0,
  proposal: null,
  final: false,
  resumed: false,
}

/** The failure in a sentence; a split edit that failed in one step names the step first. */
export function jobProblem(error: Pick<JobError, 'code' | 'step'>): string {
  const reason = (messages.ai.errors as Record<string, string | undefined>)[error.code] ?? messages.errors.unknown
  if (!error.step) return reason
  return `${messages.ai.stepFailed(error.step.index, error.step.total, error.step.text)} ${reason}`
}

/** The quota starts over at midnight in Vietnam (UTC+7, no daylight saving), as the services count it. */
export function nextQuotaReset(now = Date.now()): string {
  const offsetMs = 7 * 3600 * 1000
  const local = new Date(now + offsetMs)
  const midnight = Date.UTC(local.getUTCFullYear(), local.getUTCMonth(), local.getUTCDate() + 1) - offsetMs
  return new Date(midnight).toISOString()
}

/** A refused request in a sentence; for the quota, with the time it starts over. */
export function requestProblem(error: unknown): string {
  if (error instanceof ApiError && error.code === 'quota-exceeded') {
    // The gateway refuses before the AI service and says when only in Retry-After; the reset time is known anyway.
    const resetsAt = error.problem?.resetsAt ?? nextQuotaReset()
    return `${messages.ai.errors['quota-exceeded']} ${messages.ai.quotaResets(formatTime(resetsAt))}`
  }
  return errorMessage(error)
}

/** A run as the job's stored state says, for when the progress stream could not tell. */
function fromJob(current: AiRun, job: Job): AiRun {
  switch (job.status) {
    case 'succeeded':
      return {
        ...current,
        status: 'succeeded',
        stage: 'done',
        snapshotId: job.snapshotId,
        changeSet: job.changeSet ?? [],
        warningCount: job.warnings?.length ?? 0,
        problem: null,
        final: true,
      }
    case 'failed': {
      const error = job.error ?? { code: 'internal', message: '' }
      return { ...current, status: 'failed', stage: 'failed', error, problem: jobProblem(error), final: true }
    }
    case 'cancelled':
      return { ...current, status: 'cancelled', stage: 'cancelled', problem: null, proposal: null, final: true }
    default:
      if (job.stage === 'review' && job.proposal) {
        // The steps of a split edit are the job's own record; the stored proposal holds only the change set.
        const proposal = { ...job.proposal, editSteps: job.proposal.editSteps ?? job.editSteps ?? undefined }
        return { ...current, status: 'review', stage: 'review', proposal, problem: null, final: false }
      }
      return { ...current, problem: messages.ai.progressLost, final: false }
  }
}

export type AiJobControls = {
  run: AiRun
  /** Resolves with the state the run reached: `final` says whether the server has confirmed it. */
  start: (request: GenerateRequest | EditRequest) => Promise<AiRun>
  /** Follows a job that already exists: one this page lost sight of in a reload, or sent from another tab. */
  resume: (jobId: string) => Promise<AiRun>
  cancel: () => Promise<void>
  /** Write the proposal of a run waiting for review (only some diagrams of a generate, when named). */
  approve: (diagrams?: DiagramKind[]) => Promise<void>
  /** Throw the proposal away; the run ends `cancelled`. */
  discard: () => Promise<void>
  reset: () => void
}

/**
 * One AI job at a time from this panel: create it, follow its progress over SSE, keep the outcome. What the job
 * changed is the collaboration service's change set, carried by the `done` event.
 */
export function useAiJob(): AiJobControls {
  const [run, setRun] = useState<AiRun>(IDLE)
  const abort = useRef<AbortController | null>(null)
  const jobId = useRef<string | null>(null)

  useEffect(() => () => abort.current?.abort(), [])

  const follow = useCallback(async (id: string, controller: AbortController, resumed: boolean): Promise<AiRun> => {
    jobId.current = id
    let current: AiRun = { ...IDLE, status: 'running', jobId: id, stage: 'queued', resumed }
    setRun(current)
    const update = (next: AiRun) => {
      current = next
      if (!controller.signal.aborted) setRun(next)
    }
    try {
      await streamJobEvents(id, {
        signal: controller.signal,
        onEvent: (event) => {
          if (event.stage === 'review') {
            update({
              ...current,
              status: 'review',
              stage: 'review',
              proposal: {
                changeSet: event.changeSet ?? [],
                diagrams: event.diagrams ?? [],
                expiresAt: event.expiresAt ?? '',
                editSteps: event.editSteps,
              },
              editStep: null,
            })
          } else if (event.stage === 'done') {
            update({
              ...current,
              status: 'succeeded',
              stage: 'done',
              snapshotId: event.snapshotId ?? null,
              changeSet: event.changeSet ?? [],
              warningCount: event.warnings?.length ?? 0,
              proposal: null,
              final: true,
            })
          } else if (event.stage === 'failed') {
            const error = event.error ?? { code: 'internal', message: '' }
            update({ ...current, status: 'failed', stage: 'failed', error, problem: jobProblem(error), final: true })
          } else if (event.stage === 'cancelled') {
            const expired = event.error?.code === 'review-expired'
            update({
              ...current,
              status: 'cancelled',
              stage: 'cancelled',
              proposal: null,
              problem: expired ? jobProblem(event.error!) : null,
              final: true,
            })
          } else {
            update({
              ...current,
              status: 'running',
              stage: event.stage,
              attempt: event.stage === 'repairing' ? (event.attempt ?? 1) : null,
              editStep: event.editStep ?? null,
            })
          }
        },
      })
    } catch {
      // The stream gave up; the job itself may well be running on. Ask for its state instead of guessing.
      try {
        update(fromJob(current, await getJob(id)))
      } catch {
        update({ ...current, problem: messages.ai.progressLost, final: false })
      }
    }
    return current
  }, [])

  const start = useCallback(
    async (request: GenerateRequest | EditRequest): Promise<AiRun> => {
      abort.current?.abort()
      const controller = new AbortController()
      abort.current = controller
      setRun({ ...IDLE, status: 'starting' })
      let id: string
      try {
        id = await createJob(request)
      } catch (error) {
        // Refused: no job exists, so nothing will ever be written.
        const failed: AiRun = { ...IDLE, status: 'failed', problem: requestProblem(error), final: true }
        setRun(failed)
        return failed
      }
      return follow(id, controller, false)
    },
    [follow],
  )

  const resume = useCallback(
    (id: string): Promise<AiRun> => {
      abort.current?.abort()
      const controller = new AbortController()
      abort.current = controller
      // The service replays the job's events from the first, so the run catches up with where the job is.
      return follow(id, controller, true)
    },
    [follow],
  )

  const cancel = useCallback(async () => {
    if (!jobId.current) return
    try {
      await cancelJob(jobId.current)
    } catch (error) {
      // Too late (applying) or already over: say so; the stream will bring the real end.
      toast.error(errorMessage(error))
    }
  }, [])

  const approve = useCallback(async (diagrams?: DiagramKind[]) => {
    if (!jobId.current) return
    try {
      // The stream brings `applying` and then the end; the answer only matters when it says no.
      await approveJob(jobId.current, diagrams)
    } catch (error) {
      toast.error(errorMessage(error))
    }
  }, [])

  const reset = useCallback(() => {
    abort.current?.abort()
    jobId.current = null
    setRun(IDLE)
  }, [])

  return { run, start, resume, cancel, approve, discard: cancel, reset }
}

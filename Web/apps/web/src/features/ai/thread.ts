// The AI panel reads as a conversation: each of the user's own jobs is a turn (their request, then the AI's answer),
// and runs the document knows of but the user's history does not — other members' runs, or the user's own beyond
// the loaded page — sit between them as notes. The model itself is single-turn: every request is answered against
// the diagram as it is now, never against this thread, which is only how the panel shows what happened.
import type { AiBatch } from '@/features/collab'
import type { JobSummary } from './api'
import type { AiRun } from './use-ai-job'

export type Task = JobSummary['task']

/** What the panel itself sent, kept until the next request: the history only stores a shortened prompt. */
export type PendingTurn = { task: Task; prompt: string; at: number }

export type Turn = {
  type: 'turn'
  id: string
  at: number
  task: Task
  prompt: string
  /** `prompt` is the history's shortened copy of a longer request, which can be read in full. */
  promptTruncated: boolean
  jobId: string | null
  /** The stored job, or null while the history has not listed it yet (or it was refused before it existed). */
  job: JobSummary | null
  /** What the document recorded of the run: its change set, and the batch to undo. */
  batch: AiBatch | null
  /** The run this panel is following, which knows more than the stored job (stage, problem, warnings). */
  live: AiRun | null
}

export type Note = { type: 'note'; id: string; at: number; batch: AiBatch }

export type ThreadItem = Turn | Note

/** Oldest first, as a chat reads. */
export function buildThread(
  jobs: readonly JobSummary[],
  batches: readonly AiBatch[],
  run: AiRun,
  pending: PendingTurn | null,
): ThreadItem[] {
  const batchOf = new Map(batches.flatMap((batch) => (batch.jobId ? [[batch.jobId, batch] as const] : [])))
  // A run picked up from the history was not sent from here: its request is the stored one, whatever is pending.
  const sent = run.resumed ? null : pending
  const live = run.status !== 'idle' && (sent || run.resumed) ? run : null
  const turns: Turn[] = jobs.map((job) => {
    const following = live !== null && live.jobId === job.id
    return {
      type: 'turn',
      id: job.id,
      at: Date.parse(job.createdAt),
      task: job.task,
      prompt: following && sent ? sent.prompt : job.prompt,
      promptTruncated: !(following && sent) && job.promptTruncated === true,
      jobId: job.id,
      job,
      batch: batchOf.get(job.id) ?? null,
      live: following ? live : null,
    }
  })
  if (live && sent && !jobs.some((job) => job.id === live.jobId)) {
    turns.push({
      type: 'turn',
      id: live.jobId ?? 'pending',
      at: sent.at,
      task: sent.task,
      prompt: sent.prompt,
      promptTruncated: false,
      jobId: live.jobId,
      job: null,
      batch: live.jobId ? (batchOf.get(live.jobId) ?? null) : null,
      live,
    })
  }
  const told = new Set(turns.flatMap((turn) => (turn.jobId ? [turn.jobId] : [])))
  const notes: Note[] = batches
    .filter((batch) => !batch.jobId || !told.has(batch.jobId))
    .map((batch) => ({ type: 'note', id: batch.id, at: batch.at, batch }))
  return [...turns, ...notes].sort((a, b) => a.at - b.at)
}

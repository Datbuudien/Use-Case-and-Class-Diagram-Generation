// What one AI job did, read from what the AI service stored about it: its model calls (one row each, with outcome,
// lint errors, tokens, latency and whether LiteLLM fell back) and the change set the collaboration service computed
// on apply. Every sentence here is built from those records; nothing the model wrote is ever shown as a summary.
import { messages } from '@/messages'
import { localeTag } from '@/shared/lib/locale'
import type { Change, JobDetail, JobStep, LintIssue } from './api'
import { changeMessage } from './change-messages'

export type StepAttempts = {
  step: JobStep['step']
  /** Model calls for this diagram, refused answers asked again included. */
  calls: number
  /** Highest repair round reached; 0 when the first answer was used. */
  repairRounds: number
}

export type RepairRound = {
  seq: number
  step: JobStep['step']
  attempt: number
  outcome: string | null
  errors: LintIssue[]
}

export type ChangeCounts = Record<Change['op'], number>

export type JobDigest = {
  calls: number
  attempts: StepAttempts[]
  /** Calls whose answer was sent back with errors (lint/schema → repair, or refused output), in call order. */
  repairs: RepairRound[]
  /** Models that answered in place of the requested one, in first-use order. */
  fallbackModels: string[]
  /** Every model that answered, in first-use order. */
  models: string[]
  latencyMs: number
  tokensIn: number
  tokensOut: number
  counts: ChangeCounts
  /** One sentence per change, in the order of the stored change set. */
  changeMessages: string[]
  warnings: LintIssue[]
  /** Errors still left when a job failed on lint (from the job's error). */
  remainingErrors: LintIssue[]
}

const REPAIR_OUTCOMES: ReadonlySet<string> = new Set(['repair', 'rejected'])

const distinct = (values: string[]): string[] => [...new Set(values)]

const toIssue = (value: Record<string, unknown>): LintIssue => ({
  code: typeof value.code === 'string' ? value.code : '?',
  path: typeof value.path === 'string' ? value.path : '',
  message: typeof value.message === 'string' ? value.message : '',
})

export function digestJob(job: JobDetail): JobDigest {
  const steps = [...job.steps].sort((a, b) => a.seq - b.seq)
  const attempts = new Map<JobStep['step'], StepAttempts>()
  for (const step of steps) {
    const entry = attempts.get(step.step) ?? { step: step.step, calls: 0, repairRounds: 0 }
    entry.calls += 1
    entry.repairRounds = Math.max(entry.repairRounds, step.attempt)
    attempts.set(step.step, entry)
  }
  const changeSet = job.changeSet ?? []
  const counts: ChangeCounts = { added: 0, updated: 0, deleted: 0 }
  for (const change of changeSet) counts[change.op] += 1

  return {
    calls: steps.length,
    attempts: [...attempts.values()],
    repairs: steps
      .filter((step) => step.outcome !== null && REPAIR_OUTCOMES.has(step.outcome) && step.lintErrors.length > 0)
      .map((step) => ({
        seq: step.seq,
        step: step.step,
        attempt: step.attempt,
        outcome: step.outcome,
        errors: step.lintErrors,
      })),
    fallbackModels: distinct(steps.filter((step) => step.fallback === true).map((step) => step.model)),
    models: distinct(steps.map((step) => step.model)),
    latencyMs: steps.reduce((sum, step) => sum + step.latencyMs, 0),
    tokensIn: steps.reduce((sum, step) => sum + step.tokensIn, 0),
    tokensOut: steps.reduce((sum, step) => sum + step.tokensOut, 0),
    counts,
    changeMessages: changeSet.map(changeMessage),
    warnings: job.warnings ?? [],
    remainingErrors: (job.error?.lintErrors ?? []).map(toIssue),
  }
}

/** "Đã thêm 2, cập nhật 1, xoá 1 phần tử", leaving out operations that did not happen; null when nothing changed. */
export function changeSummary(counts: ChangeCounts): string | null {
  const words = messages.ai.history.changeCount
  const parts = (['added', 'updated', 'deleted'] as const)
    .filter((op) => counts[op] > 0)
    .map((op) => `${words[op]} ${counts[op]}`)
  return parts.length === 0 ? null : messages.ai.history.changeSummary(parts)
}

const integer = new Intl.NumberFormat(localeTag)
const seconds = new Intl.NumberFormat(localeTag, { minimumFractionDigits: 1, maximumFractionDigits: 1 })

export const formatCount = (value: number): string => integer.format(value)

/** Model time in seconds with one decimal, as the latency measurements are reported ("82,8 giây"). */
export const formatLatency = (ms: number): string => messages.ai.history.seconds(seconds.format(ms / 1000))

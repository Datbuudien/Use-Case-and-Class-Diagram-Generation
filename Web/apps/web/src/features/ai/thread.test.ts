import { describe, expect, it } from 'vitest'
import type { AiBatch } from '@/features/collab'
import type { JobSummary } from './api'
import { buildThread, type Turn } from './thread'
import type { AiRun } from './use-ai-job'

const at = (minute: number) => Date.UTC(2026, 9, 30, 3, minute)

const job = (id: string, minute: number, status: JobSummary['status'] = 'succeeded'): JobSummary => ({
  id,
  projectId: 'p',
  task: 'edit',
  status,
  stage: 'done',
  prompt: `stored ${id}`,
  createdAt: new Date(at(minute)).toISOString(),
  finishedAt: null,
})

const batch = (id: string, jobId: string | null, minute: number): AiBatch => ({
  id,
  at: at(minute) + 30_000,
  jobId,
  userId: 'u',
  diagramId: 'd',
  keys: [],
  changeSet: [],
})

const run = (patch: Partial<AiRun>): AiRun => ({
  status: 'running',
  jobId: null,
  stage: 'queued',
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
  ...patch,
})
const IDLE = run({ status: 'idle', stage: null })

describe('the AI conversation', () => {
  it('reads oldest first, with each job’s batch inside its turn and other runs as notes', () => {
    const thread = buildThread(
      [job('j2', 10), job('j1', 2)],
      [batch('b-other', 'jx', 5), batch('b1', 'j1', 2)],
      IDLE,
      null,
    )
    expect(thread.map((item) => item.id)).toEqual(['j1', 'b-other', 'j2'])
    expect((thread[0] as Turn).batch?.id).toBe('b1')
    expect((thread[2] as Turn).batch).toBeNull()
  })

  it('follows the run on the turn the history already lists, with the full prompt the panel sent', () => {
    const live = run({ jobId: 'j2', stage: 'generating_usecase' })
    const thread = buildThread([job('j2', 10, 'running')], [], live, {
      task: 'edit',
      prompt: 'the whole request',
      at: at(10),
    })
    expect(thread).toHaveLength(1)
    expect(thread[0]).toMatchObject({ type: 'turn', prompt: 'the whole request', live })
  })

  it('adds the run at the end while the history has not listed it, or when it was refused', () => {
    const refused = run({ status: 'failed', problem: 'quota', final: true })
    const thread = buildThread([job('j1', 2)], [], refused, { task: 'generate', prompt: 'p', at: at(20) })
    expect(thread.map((item) => item.id)).toEqual(['j1', 'pending'])
    expect(thread[1]).toMatchObject({ jobId: null, task: 'generate', live: refused, job: null })
  })

  it('follows a run picked up from the history on its stored request, not on what was sent last', () => {
    const live = run({ jobId: 'j2', stage: 'review', status: 'review', resumed: true })
    const thread = buildThread([{ ...job('j2', 10, 'running'), promptTruncated: true }], [], live, {
      task: 'edit',
      prompt: 'an earlier request',
      at: at(1),
    })
    expect(thread).toHaveLength(1)
    expect(thread[0]).toMatchObject({ prompt: 'stored j2', promptTruncated: true, live })
  })

  it('has no live turn before anything was sent', () => {
    expect(buildThread([], [], IDLE, null)).toEqual([])
  })
})

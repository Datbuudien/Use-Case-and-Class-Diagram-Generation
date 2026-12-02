// Job records as GET /api/ai/jobs/{id} returns them, for the history tests. Parsed through the real schema so a
// fixture that drifts from what the service sends fails here rather than passing silently.
import { JobDetailSchema, type JobDetail, type JobStep } from '@/features/ai/api'

export const PROJECT_ID = '11111111-2222-3333-4444-555555555555'

type StepInput = {
  step: JobStep['step']
  attempt: number
  outcome: string | null
  model?: string
  fallback?: boolean | null
  tokensIn?: number
  tokensOut?: number
  latencyMs?: number
  lintErrors?: unknown[]
  errorCode?: string | null
}

export function jobJson(overrides: Record<string, unknown> = {}, steps: StepInput[] = []): Record<string, unknown> {
  return {
    id: 'job-1',
    projectId: PROJECT_ID,
    task: 'generate',
    targets: ['usecase', 'class'],
    diagramId: null,
    diagramIds: {},
    language: 'vi',
    status: 'succeeded',
    stage: 'done',
    prompt: 'Hệ thống thư viện',
    anonymized: true,
    requirementsSource: null,
    promptVersion: 'v1',
    modelAlias: 'uml-default',
    snapshotId: 'snap-1',
    changeSet: [],
    warnings: null,
    error: null,
    createdAt: '2026-10-19T08:00:00Z',
    startedAt: '2026-10-19T08:00:01Z',
    finishedAt: '2026-10-19T08:01:30Z',
    ...overrides,
    steps: steps.map((step, index) => ({
      seq: index + 1,
      requestedModel: 'uml-default',
      model: 'ollama/uml-qwen3-8b',
      errorCode: null,
      tokensIn: 1000,
      tokensOut: 500,
      latencyMs: 10_000,
      cacheHit: false,
      costUsd: null,
      fallback: false,
      lintErrors: [],
      fixes: [],
      ...step,
    })),
  }
}

export const job = (overrides: Record<string, unknown> = {}, steps: StepInput[] = []): JobDetail =>
  JobDetailSchema.parse(jobJson(overrides, steps))

export const lint = (code: string, path: string, message = `${code} message`) => ({ code, path, message })

export const change = (op: string, kind: string, name: string, diagram = 'class') => ({
  op,
  diagram,
  diagramId: `d-${diagram}`,
  kind,
  ref: `${kind}-${name}`,
  name,
  key: `k-${name}`,
})

// Progress of an AI job, read from the server-sent events of GET /api/ai/jobs/{id}/events.
//
// EventSource cannot send an Authorization header and the access token is never put in a URL or a cookie, so the
// stream is read with fetch and parsed here. A dropped connection is resumed with Last-Event-ID — the service
// replays what came after it — and an expired token is refreshed once, as every other call does.
import { z } from 'zod'
import { getAccessToken, refreshAccessToken } from '@/shared/api/access-token'
import { ApiError, ProblemDetailSchema } from '@/shared/api/problem'
import { ChangeSchema } from '@/features/collab'
import { EditStepRefSchema, EditStepSchema, JobErrorSchema, ProposedDiagramSchema } from './api'

export const STAGES = [
  'queued',
  'generating_usecase',
  'repairing',
  'generating_class',
  'review',
  'applying',
  'done',
  'failed',
  'cancelled',
] as const
export type Stage = (typeof STAGES)[number]
export const TERMINAL_STAGES: ReadonlySet<Stage> = new Set(['done', 'failed', 'cancelled'])

const EventDataSchema = z.object({
  stage: z.enum(STAGES),
  attempt: z.number().optional(),
  lintErrors: z.array(z.unknown()).optional(),
  snapshotId: z.string().nullable().optional(),
  changeSet: z.array(ChangeSchema).optional(),
  warnings: z.array(z.unknown()).nullable().optional(),
  error: JobErrorSchema.optional(),
  /** `review`: the diagrams the proposal writes into, and until when it waits. */
  diagrams: z.array(ProposedDiagramSchema).optional(),
  expiresAt: z.string().optional(),
  /** `generating_*` / `repairing` of a split edit: the step being worked on. */
  editStep: EditStepRefSchema.optional(),
  /** `review` of a split edit: every step and what became of it. */
  editSteps: z.array(EditStepSchema).optional(),
})
export type JobEvent = z.infer<typeof EventDataSchema>

export type RawEvent = { id: string | null; event: string; data: string }

/**
 * Splits what has arrived so far into complete events (blank-line separated, `field: value` lines, CRLF or LF) and
 * the incomplete tail to keep for the next chunk. Comment lines (the keep-alive pings) are skipped.
 */
export function parseSse(buffer: string): { events: RawEvent[]; rest: string } {
  const text = buffer.replace(/\r\n?/g, '\n')
  const blocks = text.split('\n\n')
  const rest = blocks.pop() ?? ''
  const events: RawEvent[] = []
  for (const block of blocks) {
    let id: string | null = null
    let event = 'message'
    const data: string[] = []
    for (const line of block.split('\n')) {
      if (line === '' || line.startsWith(':')) continue
      const colon = line.indexOf(':')
      const field = colon < 0 ? line : line.slice(0, colon)
      const value = colon < 0 ? '' : line.slice(colon + 1).replace(/^ /, '')
      if (field === 'id') id = value
      else if (field === 'event') event = value
      else if (field === 'data') data.push(value)
    }
    if (data.length > 0) events.push({ id, event, data: data.join('\n') })
  }
  return { events, rest }
}

export type StreamOptions = {
  signal?: AbortSignal
  onEvent: (event: JobEvent) => void
  /** Reconnections after a dropped stream before giving up. */
  retries?: number
  retryDelayMs?: number
}

/** Longest wait between two reconnections. */
const MAX_RETRY_DELAY_MS = 10_000

export class StreamLost extends Error {
  constructor() {
    super('the progress stream ended before the job did, too many times')
    this.name = 'StreamLost'
  }
}

const sleep = (ms: number, signal?: AbortSignal) =>
  new Promise<void>((resolve) => {
    const timer = setTimeout(resolve, ms)
    signal?.addEventListener('abort', () => clearTimeout(timer), { once: true })
  })

/** Resolves after the terminal event (done, failed or cancelled), or when aborted. */
export async function streamJobEvents(jobId: string, options: StreamOptions): Promise<void> {
  const { signal, onEvent, retries = 5, retryDelayMs = 1000 } = options
  let lastId: string | null = null
  let refreshed = false
  // Reconnections in a row that brought nothing new. A stream that ends cleanly without the job's end counts as much
  // as one that breaks: each reconnect also costs a request against the AI route's rate limit.
  let failures = 0
  for (;;) {
    try {
      const token = getAccessToken()
      const response = await fetch(`/api/ai/jobs/${jobId}/events`, {
        credentials: 'include',
        signal,
        headers: {
          Accept: 'text/event-stream',
          ...(token === null ? {} : { Authorization: `Bearer ${token}` }),
          ...(lastId === null ? {} : { 'Last-Event-ID': lastId }),
        },
      })
      if (response.status === 401 && !refreshed) {
        refreshed = true
        if ((await refreshAccessToken()) !== null) continue
      }
      if (!response.ok || !response.body) {
        const problem = ProblemDetailSchema.safeParse(await response.json().catch(() => null))
        throw new ApiError(response.status, problem.success ? problem.data : null)
      }
      const reader = response.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''
      for (;;) {
        const { value, done } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })
        const parsed = parseSse(buffer)
        buffer = parsed.rest
        for (const raw of parsed.events) {
          // id 0 is the one-off summary of a job the service no longer streams; it is not a resume point.
          if (raw.id && raw.id !== '0') {
            // Already delivered (a replay overlapping what came before the drop): neither repeated nor progress.
            if (lastId !== null && Number(raw.id) <= Number(lastId)) continue
            lastId = raw.id
          }
          const data = EventDataSchema.safeParse(JSON.parse(raw.data))
          if (!data.success) continue
          failures = 0
          onEvent(data.data)
          if (TERMINAL_STAGES.has(data.data.stage)) return
        }
      }
    } catch (error) {
      if (signal?.aborted) return
      if (error instanceof ApiError) throw error
    }
    if (signal?.aborted) return
    // The stream ended before the job did: the connection dropped. Resume after the last event received.
    failures += 1
    if (failures > retries) throw new StreamLost()
    await sleep(Math.min(retryDelayMs * failures, MAX_RETRY_DELAY_MS), signal)
  }
}

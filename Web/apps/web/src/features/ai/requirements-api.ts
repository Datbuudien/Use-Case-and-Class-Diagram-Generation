// The requirements writer of the AI service: clarifying questions about a short request, then a drafted
// requirements text streamed as server-sent events. The user reviews the draft; only what they approve becomes the
// prompt of a generate job (POST /api/ai/jobs, unchanged).
//
// The draft is a POST, so — as for job progress — the stream is read with fetch and parsed by parseSse. A POST is
// not resumable: a dropped stream is reported, not reconnected.
import { z } from 'zod'
import { getAccessToken, refreshAccessToken } from '@/shared/api/access-token'
import { api, jsonBody } from '@/shared/api/http'
import { ApiError, ProblemDetailSchema } from '@/shared/api/problem'
import { parseSse } from './job-events'

export type WriterLanguage = 'vi' | 'en'

export const QuestionSchema = z.object({
  id: z.string(),
  text: z.string(),
  suggestions: z.array(z.string()),
})
export type Question = z.infer<typeof QuestionSchema>

const ClarifySchema = z.object({ questions: z.array(QuestionSchema).max(3) })

export type ClarifyRequest = { projectId: string; prompt: string; language: WriterLanguage }

/** An answer as shown to the user: the question travels with it, the server keeps nothing between the calls. */
export type DraftAnswer = { questionId: string; question: string; answer: string }

export type DraftRequest = ClarifyRequest & { answers?: DraftAnswer[] }

export const DraftWarningSchema = z.object({ code: z.string(), message: z.string() })

export const DraftDoneSchema = z.object({
  /** The final text: it replaces whatever the deltas showed. */
  text: z.string(),
  words: z.number(),
  model: z.string(),
  tokensIn: z.number(),
  tokensOut: z.number(),
  warnings: z.array(DraftWarningSchema).catch([]),
})
export type DraftDone = z.infer<typeof DraftDoneSchema>

const DeltaSchema = z.object({ text: z.string() })
const DraftErrorSchema = z.object({ code: z.string(), message: z.string().catch('') })

/** 0 to 3 questions; none when the request is specific enough (or the writer had nothing usable to ask). */
export const clarifyRequirements = (request: ClarifyRequest, signal?: AbortSignal): Promise<Question[]> =>
  api('/ai/requirements/clarify', ClarifySchema, { ...jsonBody(request), signal }).then((answer) => answer.questions)

/** The stream ended with an `error` event: the writer could not produce a text. */
export class DraftFailed extends Error {
  constructor(readonly code: string) {
    super(`the requirements draft failed: ${code}`)
    this.name = 'DraftFailed'
  }
}

/** The stream ended without `done` or `error`: the connection dropped. */
export class DraftStreamLost extends Error {
  constructor() {
    super('the draft stream ended before the draft did')
    this.name = 'DraftStreamLost'
  }
}

export type DraftStreamOptions = {
  signal?: AbortSignal
  /** A new piece of the text. */
  onDelta: (text: string) => void
  /** Forget the text shown so far: the writer is asked again. */
  onReset: () => void
}

/**
 * Streams one draft and resolves with the `done` event. Refused requests (403, 429, 400) reject with {@link ApiError}
 * before any event; `error` rejects with {@link DraftFailed}. Aborting the signal closes the connection, which stops
 * the writer on the server.
 */
export async function streamDraft(request: DraftRequest, options: DraftStreamOptions): Promise<DraftDone> {
  const { signal, onDelta, onReset } = options
  let refreshed = false
  for (;;) {
    const token = getAccessToken()
    const response = await fetch('/api/ai/requirements/draft', {
      method: 'POST',
      credentials: 'include',
      signal,
      headers: {
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
        ...(token === null ? {} : { Authorization: `Bearer ${token}` }),
      },
      body: JSON.stringify(request),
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
        const data: unknown = JSON.parse(raw.data)
        if (raw.event === 'delta') {
          const delta = DeltaSchema.safeParse(data)
          if (delta.success) onDelta(delta.data.text)
        } else if (raw.event === 'reset') {
          onReset()
        } else if (raw.event === 'done') {
          return DraftDoneSchema.parse(data)
        } else if (raw.event === 'error') {
          const error = DraftErrorSchema.safeParse(data)
          throw new DraftFailed(error.success ? error.data.code : 'internal')
        }
      }
    }
    throw new DraftStreamLost()
  }
}

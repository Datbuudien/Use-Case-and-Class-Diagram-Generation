import { useCallback, useEffect, useRef, useState } from 'react'
import { messages } from '@/messages'
import {
  clarifyRequirements,
  DraftFailed,
  DraftStreamLost,
  streamDraft,
  type DraftAnswer,
  type DraftDone,
  type Question,
  type WriterLanguage,
} from './requirements-api'
import { requestProblem } from './use-ai-job'

/**
 * idle → clarifying → questions? → drafting → proposal; `stopped` and `failed` end it early. The session is over once
 * the user generates (from the draft or the original), edits the draft in the composer, or sends something else.
 */
export type WriterPhase = 'idle' | 'clarifying' | 'questions' | 'drafting' | 'proposal' | 'stopped' | 'failed'

export type WriterSession = {
  phase: WriterPhase
  /** The short request as the user sent it. */
  original: string
  language: WriterLanguage
  at: number
  questions: Question[]
  /** What the draft was asked with: answered questions only. */
  answers: DraftAnswer[]
  /** The draft so far while it streams, the final text once done. */
  text: string
  done: DraftDone | null
  problem: string | null
  problemCode: string | null
}

const IDLE: WriterSession = {
  phase: 'idle',
  original: '',
  language: 'vi',
  at: 0,
  questions: [],
  answers: [],
  text: '',
  done: null,
  problem: null,
  problemCode: null,
}

const writerErrors = messages.ai.writer.errors as Record<string, string | undefined>
const aiErrors = messages.ai.errors as Record<string, string | undefined>

function problemOf(error: unknown): { problem: string; problemCode: string | null } {
  if (error instanceof DraftFailed) {
    return { problem: writerErrors[error.code] ?? aiErrors[error.code] ?? aiErrors.internal!, problemCode: error.code }
  }
  if (error instanceof DraftStreamLost) return { problem: messages.ai.writer.streamLost, problemCode: 'stream-lost' }
  // A refused request (403, 429 with the time the quota starts over, 400) or no connection at all.
  return { problem: requestProblem(error), problemCode: null }
}

export type WriterOptions = {
  projectId: string
  /** The writer failed or was stopped: the original request goes back to the composer. */
  onGiveBack: (original: string) => void
  /** A writer call is over: it may have spent tokens, or been refused for the quota. */
  onSettled: () => void
}

export type WriterControls = {
  session: WriterSession
  /** Waiting for the server: the composer shows a stop button. */
  busy: boolean
  start: (original: string, language: WriterLanguage) => Promise<void>
  /** Draft with these answers (blank ones left out by the caller), or with none to skip the questions. */
  answer: (answers: DraftAnswer[]) => Promise<void>
  stop: () => void
  reset: () => void
}

/**
 * One writer session at a time from the panel: questions about the short request, then a draft streamed into the
 * proposal. A new start, a stop or a reset aborts whatever call is open — which, for a draft, stops the writer on the
 * server.
 */
export function useRequirementsWriter({ projectId, onGiveBack, onSettled }: WriterOptions): WriterControls {
  const [session, setSession] = useState<WriterSession>(IDLE)
  const current = useRef<WriterSession>(IDLE)
  const abort = useRef<AbortController | null>(null)

  useEffect(() => () => abort.current?.abort(), [])

  const show = useCallback((next: WriterSession) => {
    current.current = next
    setSession(next)
  }, [])

  const renew = useCallback(() => {
    abort.current?.abort()
    const controller = new AbortController()
    abort.current = controller
    return controller
  }, [])

  const fail = useCallback(
    (base: WriterSession, error: unknown) => {
      show({ ...base, phase: 'failed', text: '', done: null, ...problemOf(error) })
      onGiveBack(base.original)
      onSettled()
    },
    [show, onGiveBack, onSettled],
  )

  const draft = useCallback(
    async (base: WriterSession, answers: DraftAnswer[]) => {
      const controller = renew()
      let latest: WriterSession = {
        ...base,
        phase: 'drafting',
        answers,
        text: '',
        done: null,
        problem: null,
        problemCode: null,
      }
      show(latest)
      const update = (next: WriterSession) => {
        latest = next
        if (!controller.signal.aborted) show(next)
      }
      try {
        const done = await streamDraft(
          {
            projectId,
            prompt: base.original,
            language: base.language,
            ...(answers.length > 0 ? { answers } : {}),
          },
          {
            signal: controller.signal,
            onDelta: (piece) => update({ ...latest, text: latest.text + piece }),
            onReset: () => update({ ...latest, text: '' }),
          },
        )
        update({ ...latest, phase: 'proposal', text: done.text, done })
        onSettled()
      } catch (error) {
        if (!controller.signal.aborted) fail(latest, error)
      }
    },
    [projectId, renew, show, fail, onSettled],
  )

  const start = useCallback(
    async (original: string, language: WriterLanguage) => {
      const controller = renew()
      const base: WriterSession = { ...IDLE, phase: 'clarifying', original, language, at: Date.now() }
      show(base)
      let questions: Question[]
      try {
        questions = await clarifyRequirements({ projectId, prompt: original, language }, controller.signal)
      } catch (error) {
        if (!controller.signal.aborted) fail(base, error)
        return
      }
      if (controller.signal.aborted) return
      onSettled()
      if (questions.length > 0) show({ ...base, phase: 'questions', questions })
      else await draft(base, [])
    },
    [projectId, renew, show, fail, draft, onSettled],
  )

  const answer = useCallback(
    async (answers: DraftAnswer[]) => {
      if (current.current.phase === 'questions') await draft(current.current, answers)
    },
    [draft],
  )

  const stop = useCallback(() => {
    const open = current.current
    if (open.phase !== 'clarifying' && open.phase !== 'drafting') return
    abort.current?.abort()
    show({ ...open, phase: 'stopped', text: '', done: null })
    onGiveBack(open.original)
    onSettled()
  }, [show, onGiveBack, onSettled])

  const reset = useCallback(() => {
    abort.current?.abort()
    show(IDLE)
  }, [show])

  const busy = session.phase === 'clarifying' || session.phase === 'drafting'
  return { session, busy, start, answer, stop, reset }
}

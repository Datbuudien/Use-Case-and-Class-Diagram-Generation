import { FileText, MessageCircleQuestion, Pencil, Sparkles, Undo2 } from 'lucide-react'
import { useEffect, useId, useRef, useState, type HTMLAttributes, type KeyboardEvent, type ReactNode } from 'react'
import { cn } from 'cn'
import { messages } from '@/messages'
import { Button } from '@/shared/ui/button'
import { AssistantBubble, TypingDots, UserBubble } from './AiThread'
import type { DraftAnswer, Question } from './requirements-api'
import type { WriterSession } from './use-requirements-writer'
import { wordCount } from './writer-routing'

const writer = messages.ai.writer

export type RequirementsWriterProps = {
  session: WriterSession
  /** False while a job runs: nothing here may start another one. */
  canAct: boolean
  onAnswer: (answers: DraftAnswer[]) => void
  onSkipQuestions: () => void
  /** Generate from the original request now, whatever the writer is doing. */
  onDirect: () => void
  onUseDraft: (text: string) => void
  onEditDraft: (text: string) => void
}

/**
 * The writer's side of a short request, as chat messages after the user's own: questions to answer, then the drafted
 * requirements to approve, edit or set aside for the original request.
 */
export function RequirementsWriter({
  session,
  canAct,
  onAnswer,
  onSkipQuestions,
  onDirect,
  onUseDraft,
  onEditDraft,
}: RequirementsWriterProps) {
  const { phase } = session
  const direct = (
    <DirectLink disabled={!canAct} onClick={onDirect}>
      {writer.direct}
    </DirectLink>
  )
  const asked = session.questions.length > 0 && phase !== 'clarifying'
  return (
    <section className="flex flex-col gap-2" data-testid="ai-writer" data-phase={phase}>
      <UserBubble prompt={session.original} task="generate" at={session.at} />
      {phase === 'clarifying' && (
        <AssistantBubble testId="ai-writer-clarifying">
          <FocusOnMount className="flex flex-col gap-1.5">
            <span role="status" className="text-muted-foreground flex items-center gap-2">
              <TypingDots />
              {writer.clarifying}
            </span>
            {direct}
          </FocusOnMount>
        </AssistantBubble>
      )}
      {asked && (
        <QuestionCard
          questions={session.questions}
          answered={phase === 'questions' ? null : session.answers}
          canAct={canAct}
          onContinue={onAnswer}
          onSkip={onSkipQuestions}
          direct={direct}
        />
      )}
      {(phase === 'drafting' || phase === 'proposal') && (
        <ProposalCard
          session={session}
          canAct={canAct}
          direct={direct}
          onUse={() => onUseDraft(session.text)}
          onEdit={() => onEditDraft(session.text)}
          onOriginal={onDirect}
        />
      )}
      {(phase === 'failed' || phase === 'stopped') && (
        <AssistantBubble testId="ai-writer-problem">
          <FocusOnMount className="flex flex-col gap-1" role="status">
            {session.problem && (
              <p
                className="text-destructive"
                data-testid="ai-writer-problem-text"
                data-code={session.problemCode ?? ''}
              >
                {session.problem}
              </p>
            )}
            <p className="text-muted-foreground">{phase === 'failed' ? writer.failed : writer.stopped}</p>
          </FocusOnMount>
        </AssistantBubble>
      )}
    </section>
  )
}

/** A new card takes the keyboard focus, so a keyboard or screen reader user lands on what just appeared. */
function FocusOnMount({ children, className, ...rest }: HTMLAttributes<HTMLDivElement>) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => ref.current?.focus(), [])
  return (
    <div ref={ref} tabIndex={-1} className={cn('outline-none', className)} {...rest}>
      {children}
    </div>
  )
}

function DirectLink({ children, disabled, onClick }: { children: ReactNode; disabled: boolean; onClick: () => void }) {
  return (
    <Button
      type="button"
      variant="link"
      size="sm"
      className="text-muted-foreground hover:text-foreground h-auto self-start p-0 text-[11px]"
      disabled={disabled}
      data-testid="ai-writer-direct"
      onClick={onClick}
    >
      <Sparkles className="size-3" aria-hidden />
      {children}
    </Button>
  )
}

type QuestionCardProps = {
  questions: Question[]
  /** The answers the draft was asked with, once the user went on; null while the questions are open. */
  answered: DraftAnswer[] | null
  canAct: boolean
  onContinue: (answers: DraftAnswer[]) => void
  onSkip: () => void
  direct: ReactNode
}

function QuestionCard({ questions, answered, canAct, onContinue, onSkip, direct }: QuestionCardProps) {
  const titleId = useId()
  const [picked, setPicked] = useState<Record<string, string[]>>({})
  const [typed, setTyped] = useState<Record<string, string>>({})
  const open = answered === null
  const editable = open && canAct

  const answers: DraftAnswer[] = questions.flatMap((question) => {
    const parts = [...(picked[question.id] ?? []), (typed[question.id] ?? '').trim()].filter(Boolean)
    return parts.length > 0 ? [{ questionId: question.id, question: question.text, answer: parts.join(', ') }] : []
  })

  const toggle = (question: Question, suggestion: string) => {
    const chosen = picked[question.id] ?? []
    setPicked({
      ...picked,
      [question.id]: chosen.includes(suggestion)
        ? chosen.filter((value) => value !== suggestion)
        : [...chosen, suggestion],
    })
  }

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    // Enter in an answer goes on, unless an input method (Telex) is confirming a word with it.
    if (event.key !== 'Enter' || event.nativeEvent.isComposing || !editable) return
    event.preventDefault()
    onContinue(answers)
  }

  return (
    <AssistantBubble testId="ai-questions">
      <FocusOnMount className="flex flex-col gap-2.5" role="group" aria-labelledby={titleId}>
        <p id={titleId} className="flex items-center gap-1.5 font-medium">
          <MessageCircleQuestion className="size-3.5 shrink-0" aria-hidden />
          {writer.questionsTitle}
        </p>
        {open && <p className="text-muted-foreground text-[11px]">{writer.questionsHint}</p>}
        {questions.map((question) => {
          const chosen = picked[question.id] ?? []
          const given = answered?.find((answer) => answer.questionId === question.id)?.answer
          return (
            <fieldset
              key={question.id}
              className="flex min-w-0 flex-col gap-1.5"
              data-testid="ai-question"
              data-question-id={question.id}
              disabled={!editable}
            >
              <legend className="mb-1 text-xs">{question.text}</legend>
              {open ? (
                <>
                  {question.suggestions.length > 0 && (
                    <div className="flex flex-wrap gap-1">
                      {question.suggestions.map((suggestion) => {
                        const pressed = chosen.includes(suggestion)
                        return (
                          <button
                            key={suggestion}
                            type="button"
                            aria-pressed={pressed}
                            data-testid="ai-suggestion"
                            onClick={() => toggle(question, suggestion)}
                            className={cn(
                              'rounded-full border px-2 py-0.5 text-left text-[11px] transition-colors disabled:opacity-50',
                              pressed
                                ? 'border-brand-500/50 bg-brand-500/10 text-brand-600 dark:text-brand-300'
                                : 'bg-background hover:bg-muted',
                            )}
                          >
                            {suggestion}
                          </button>
                        )
                      })}
                    </div>
                  )}
                  <input
                    type="text"
                    value={typed[question.id] ?? ''}
                    maxLength={1000}
                    aria-label={writer.answerLabel(question.text)}
                    placeholder={writer.otherAnswer}
                    data-testid="ai-answer"
                    onChange={(event) => setTyped({ ...typed, [question.id]: event.target.value })}
                    onKeyDown={onKeyDown}
                    className="bg-background placeholder:text-muted-foreground focus-visible:border-brand-500/60 h-7 w-full rounded-lg border px-2 text-[11px] outline-none"
                  />
                </>
              ) : (
                <p className="text-muted-foreground text-[11px]" data-testid="ai-question-answer">
                  {given ?? '—'}
                </p>
              )}
            </fieldset>
          )
        })}
        {open && (
          <div className="flex flex-col gap-1.5">
            <div className="flex flex-wrap gap-2">
              <Button
                type="button"
                size="sm"
                className="h-7 text-xs"
                disabled={!canAct}
                data-testid="ai-questions-continue"
                onClick={() => onContinue(answers)}
              >
                {writer.continue}
              </Button>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                className="h-7 text-xs"
                disabled={!canAct}
                data-testid="ai-questions-skip"
                onClick={onSkip}
              >
                {writer.skipQuestions}
              </Button>
            </div>
            {direct}
          </div>
        )}
      </FocusOnMount>
    </AssistantBubble>
  )
}

type ProposalCardProps = {
  session: WriterSession
  canAct: boolean
  direct: ReactNode
  onUse: () => void
  onEdit: () => void
  onOriginal: () => void
}

function ProposalCard({ session, canAct, direct, onUse, onEdit, onOriginal }: ProposalCardProps) {
  const titleId = useId()
  const streaming = session.phase === 'drafting'
  const words = session.done?.words ?? wordCount(session.text)
  const longOrShort = session.done?.warnings.some((warning) => warning.code === 'length') ?? false
  return (
    <AssistantBubble testId="ai-draft-bubble">
      <FocusOnMount className="flex flex-col gap-2" role="group" aria-labelledby={titleId}>
        <div
          className="flex flex-col gap-2"
          data-testid="ai-draft"
          data-status={streaming ? 'streaming' : 'done'}
          aria-busy={streaming}
        >
          <p id={titleId} className="flex items-center justify-between gap-2 font-medium">
            <span className="flex items-center gap-1.5">
              <FileText className="size-3.5 shrink-0" aria-hidden />
              {writer.proposalTitle}
            </span>
            <span className="text-muted-foreground text-[10px] font-normal tabular-nums" data-testid="ai-draft-words">
              {writer.words(words)}
            </span>
          </p>
          <p
            className="bg-background/70 max-h-72 overflow-y-auto rounded-lg border px-2 py-1.5 text-[11px] leading-relaxed break-words whitespace-pre-wrap"
            data-testid="ai-draft-text"
          >
            {session.text}
            {streaming && <span className="bg-brand-500 ml-0.5 inline-block h-3 w-1 animate-pulse align-middle" />}
          </p>
          {streaming ? (
            <span className="text-muted-foreground flex items-center gap-2" role="status">
              <TypingDots />
              {writer.drafting}
            </span>
          ) : (
            <p className="sr-only" role="status">
              {writer.ready(words)}
            </p>
          )}
          {longOrShort && (
            <p className="text-amber-700 dark:text-amber-400" data-testid="ai-draft-warning">
              {writer.lengthWarning}
            </p>
          )}
        </div>
        {streaming ? (
          direct
        ) : (
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              size="sm"
              className="h-7 text-xs"
              disabled={!canAct}
              data-testid="ai-draft-use"
              onClick={onUse}
            >
              <Sparkles /> {writer.use}
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              className="h-7 text-xs"
              disabled={!canAct}
              data-testid="ai-draft-edit"
              onClick={onEdit}
            >
              <Pencil /> {writer.edit}
            </Button>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              className="h-7 text-xs"
              disabled={!canAct}
              data-testid="ai-draft-original"
              onClick={onOriginal}
            >
              <Undo2 /> {writer.original}
            </Button>
          </div>
        )}
      </FocusOnMount>
    </AssistantBubble>
  )
}

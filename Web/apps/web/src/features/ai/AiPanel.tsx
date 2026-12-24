import { useQueryClient } from '@tanstack/react-query'
import type { DiagramInfo } from '@uml/diagram-core'
import { Eye, Sparkles, X } from 'lucide-react'
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { toast } from 'sonner'
import { useSession } from '@/features/auth'
import { useAiBatches, useCollab, useDiagramSnapshot, type AiBatch } from '@/features/collab'
import { useMemberEmails } from '@/features/projects'
import { listSnapshots, RestoreChoiceDialog, useRestoreSnapshot, type SnapshotText } from '@/features/snapshots'
import { QuotaBanner } from '@/features/stats'
import { messages } from '@/messages'
import { errorMessage } from '@/shared/api/error-message'
import { queryKeys } from '@/shared/api/query-keys'
import { Button } from '@/shared/ui/button'
import { IconButton } from '@/shared/ui/icon-button'
import { Spinner } from '@/shared/ui/spinner'
import { EmptyState } from '@/shared/ui/state-view'
import { AiComposer } from './AiComposer'
import { AiThread } from './AiThread'
import { getJobPrompt, type DiagramKind } from './api'
import {
  chosenTargets,
  planNewTabs,
  planReplace,
  removeUnusedTabs,
  type GeneratePlan,
  type GenerateTargets,
  type Placement,
} from './generate-plan'
import { isActive, useMyProjectJobs } from './queries'
import { RequirementsWriter } from './RequirementsWriter'
import type { WriterLanguage } from './requirements-api'
import { buildThread, type PendingTurn, type Task, type Turn } from './thread'
import { useAiJob } from './use-ai-job'
import { useRequirementsWriter } from './use-requirements-writer'
import { isShortRequest } from './writer-routing'

export { MAX_PROMPT_CHARS } from './AiComposer'

/** The user's own jobs loaded at first, and added by each "older"; the service serves at most 100 per page. */
export const HISTORY_PAGE = 10
const MAX_HISTORY = 100

const VIETNAMESE = /[ăâđêôơưàáạảãằắặẳẵầấậẩẫèéẹẻẽềếệểễìíịỉĩòóọỏõồốộổỗờớợởỡùúụủũừứựửữỳýỵỷỹ]/i
const languageOf = (text: string): 'vi' | 'en' => (VIETNAMESE.test(text) ? 'vi' : 'en')

const chat = messages.ai.chat

export type AiPanelProps = {
  /** The project on the server; the playground has no AI. */
  projectId?: string
  activeDiagram?: DiagramInfo
  /** Opens a diagram tab, e.g. the one a generation wrote into. */
  onShowDiagram: (diagramId: string) => void
  /** A generation started here has been written into these diagrams (the editor stages them on the canvas). */
  onGenerated?: (generated: { jobId: string; diagramIds: string[] }) => void
  onClose: () => void
  /**
   * Closed is hidden, not unmounted: a job keeps its progress stream — and the tabs made for it — while the panel is
   * out of sight.
   */
  open?: boolean
}

export function AiPanel({ projectId, activeDiagram, onShowDiagram, onGenerated, onClose, open = true }: AiPanelProps) {
  return (
    <aside
      aria-label={messages.ai.title}
      data-testid="ai-panel"
      hidden={!open}
      className="bg-surface z-30 col-start-4 row-span-3 row-start-1 flex w-90 min-w-0 flex-col border-l max-lg:absolute max-lg:inset-y-0 max-lg:right-0 max-lg:shadow-lg max-sm:w-screen 2xl:w-96 [&[hidden]]:hidden"
    >
      <div className="flex h-10 shrink-0 items-center justify-between gap-2 border-b pr-1.5 pl-4">
        <h2 className="flex items-center gap-2 text-sm font-semibold">
          <Sparkles className="text-ai size-4" aria-hidden />
          {messages.ai.title}
        </h2>
        <IconButton size="icon-sm" label={messages.ai.closePanel} onClick={onClose}>
          <X />
        </IconButton>
      </div>
      {projectId ? (
        <ProjectAi
          projectId={projectId}
          activeDiagram={activeDiagram}
          onShowDiagram={onShowDiagram}
          onGenerated={onGenerated}
          open={open}
        />
      ) : (
        <EmptyState compact icon={Sparkles} title={messages.ai.projectOnly} />
      )}
    </aside>
  )
}

type ProjectAiProps = Omit<AiPanelProps, 'onClose' | 'projectId' | 'open'> & { projectId: string; open: boolean }

function ProjectAi({ projectId, activeDiagram, onShowDiagram, onGenerated, open }: ProjectAiProps) {
  const { doc, role } = useCollab()
  const canEdit = role !== 'viewer'
  const session = useSession()
  const batches = useAiBatches(doc)
  const job = useAiJob()
  const restore = useRestoreSnapshot(projectId)
  const memberEmails = useMemberEmails(projectId)
  // Waiting for review counts as busy: the project holds one AI job at a time, and the card decides it.
  const busy = job.run.status === 'starting' || job.run.status === 'running' || job.run.status === 'review'
  const queryClient = useQueryClient()
  const { jobId, final } = job.run
  const [size, setSize] = useState(HISTORY_PAGE)
  const jobs = useMyProjectJobs(projectId, size)
  const [pending, setPending] = useState<PendingTurn | null>(null)
  const [text, setText] = useState('')
  const [language, setLanguage] = useState<'vi' | 'en' | null>(null)
  const [chosenTask, setChosenTask] = useState<Task | null>(null)
  const [targets, setTargets] = useState<GenerateTargets>({ usecase: true, class: true })
  const [placement, setPlacement] = useState<Placement>('replace')
  // A generation waiting for the user to accept that it replaces diagrams with content.
  const [confirm, setConfirm] = useState<{ prompt: string; language: WriterLanguage } | null>(null)
  // The composer holds a draft the user chose to edit: it goes straight to generation, whatever its length.
  const [fromDraft, setFromDraft] = useState(false)
  const [focusRequest, setFocusRequest] = useState(0)

  const giveBack = useCallback((original: string) => {
    setText((current) => (current === '' ? original : current))
  }, [])
  const settled = useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: queryKeys.myQuota })
  }, [queryClient])
  const writer = useRequirementsWriter({ projectId, onGiveBack: giveBack, onSettled: settled })
  const writing = writer.session.phase !== 'idle'

  const snapshot = useDiagramSnapshot(doc, activeDiagram?.id ?? '')
  const elements = snapshot ? snapshot.nodes.filter((node) => node.nodeType !== 'system').length : 0
  // Until the user picks, an empty diagram is generated into and one with content is edited.
  const task: Task = chosenTask ?? (activeDiagram && elements > 0 ? 'edit' : 'generate')

  // The history lists the new job as soon as it exists and its outcome as soon as it is over.
  useEffect(() => {
    if (jobId === null) return
    void queryClient.invalidateQueries({ queryKey: queryKeys.aiJobs(projectId) })
    if (final) void queryClient.invalidateQueries({ queryKey: queryKeys.aiJob(jobId) })
  }, [jobId, final, projectId, queryClient])

  // Every run that is over — a job that spent tokens, or a request refused for the quota — changes what the banner
  // should say.
  useEffect(() => {
    if (final) void queryClient.invalidateQueries({ queryKey: queryKeys.myQuota })
  }, [final, queryClient])

  // A job of the user's that is still going but not followed here — the page was reloaded, or another tab sent it — is
  // picked up again: only a followed run can be reviewed or cancelled. A refused request (no job) keeps its message.
  const { resume } = job
  const canResume = canEdit && (job.run.status === 'idle' || (final && jobId !== null))
  const lost = canResume ? jobs.data?.items.find((item) => isActive(item.status) && item.id !== jobId) : undefined
  const lostId = lost?.id
  const lostTask = lost?.task
  // The job whose proposal was applied from this panel: applied in another tab, it must not switch diagrams here.
  const approvedHere = useRef<string | null>(null)
  const showGenerated = useRef<(jobId: string, diagramIds: string[]) => void>(() => {})
  useEffect(() => {
    showGenerated.current = (id, diagramIds) => {
      onGenerated?.({ jobId: id, diagramIds })
      if (diagramIds[0]) onShowDiagram(diagramIds[0])
    }
  })
  useEffect(() => {
    if (lostId === undefined) return
    void resume(lostId).then((result) => {
      if (result.status !== 'succeeded' || lostTask !== 'generate' || approvedHere.current !== lostId) return
      showGenerated.current(lostId, [...new Set(result.changeSet.map((change) => change.diagramId))])
    })
  }, [lostId, lostTask, resume])

  const items = useMemo(
    () => buildThread(jobs.data?.items ?? [], batches, job.run, pending),
    [jobs.data, batches, job.run, pending],
  )

  // A chat follows its newest message, unless the user has scrolled up to read. A hidden panel has no height to
  // scroll in, so opening it catches up.
  const scroller = useRef<HTMLDivElement>(null)
  const pinned = useRef(true)
  useLayoutEffect(() => {
    const element = scroller.current
    if (element && pinned.current) element.scrollTop = element.scrollHeight
  }, [items, writer.session, open])

  // Undoing an AI turn is a restore of the snapshot taken just before it, so it asks the same question as any other
  // restore: keep the current state (the AI's result and whatever came after) or not.
  const [undoTarget, setUndoTarget] = useState<string | null>(null)

  const undo = async (batch: AiBatch) => {
    try {
      const before = (await listSnapshots(projectId)).find(
        (candidate) => candidate.reason === 'before_ai' && candidate.jobId === batch.jobId,
      )
      if (!before) {
        toast.error(messages.ai.undoUnavailable)
        return
      }
      setUndoTarget(before.id)
    } catch (error) {
      toast.error(errorMessage(error))
    }
  }

  const undoTo = async (snapshotId: string, save: SnapshotText | null) => {
    try {
      await restore.mutateAsync({ snapshotId, save })
      setUndoTarget(null)
      toast.success(messages.ai.undone)
    } catch (error) {
      toast.error(errorMessage(error))
    }
  }

  const clearComposer = () => {
    setText('')
    setLanguage(null)
    setFromDraft(false)
    setConfirm(null)
    pinned.current = true
  }

  const send = (next: PendingTurn) => {
    writer.reset()
    setPending(next)
    clearComposer()
  }

  const generate = async (prompt: string, kinds: DiagramKind[], plan: GeneratePlan, lang: WriterLanguage) => {
    send({ task: 'generate', prompt, at: Date.now() })
    const result = await job.start({
      projectId,
      task: 'generate',
      prompt,
      language: lang,
      review: true,
      targets: kinds,
      ...(Object.keys(plan.diagramIds).length > 0 ? { diagramIds: plan.diagramIds } : {}),
    })
    if (result.status === 'succeeded') {
      const written = new Set([
        ...Object.values(plan.diagramIds),
        ...result.changeSet.map((change) => change.diagramId),
      ])
      if (result.jobId) onGenerated?.({ jobId: result.jobId, diagramIds: [...written] })
      const shown = plan.diagramIds.usecase ?? plan.diagramIds.class ?? result.changeSet[0]?.diagramId
      if (shown) onShowDiagram(shown)
    } else if (result.final) {
      // Only once the server has said the job is over: a job still running would write into these tabs.
      removeUnusedTabs(doc, plan.createdTabs)
    }
  }

  const edit = async (prompt: string, diagram: DiagramInfo) => {
    send({ task: 'edit', prompt, at: Date.now() })
    await job.start({
      projectId,
      task: 'edit',
      prompt,
      language: languageOf(prompt),
      diagramId: diagram.id,
      review: true,
    })
  }

  /** Generates `prompt` into the chosen diagrams — after asking, when that replaces diagrams with content. */
  const requestGenerate = (prompt: string, lang: WriterLanguage, confirmed = false) => {
    const kinds = chosenTargets(targets)
    let plan: GeneratePlan
    if (placement === 'replace') {
      plan = planReplace(doc, kinds, activeDiagram?.id)
      if (plan.overwrites.length > 0 && !confirmed) {
        setConfirm({ prompt, language: lang })
        return
      }
    } else {
      plan = planNewTabs(doc, kinds)
    }
    void generate(prompt, kinds, plan, lang)
  }

  /** Sent in generate mode: a short request is rewritten first, unless it is a draft the user edited. */
  const submitGenerate = (prompt: string) => {
    const lang = language ?? languageOf(prompt)
    if (!isShortRequest(prompt) || fromDraft) {
      requestGenerate(prompt, lang)
      return
    }
    clearComposer()
    void writer.start(prompt, lang)
  }

  const editDraft = (draft: string) => {
    writer.reset()
    setText(draft)
    setLanguage(writer.session.language)
    setFromDraft(true)
    setChosenTask('generate')
    setFocusRequest((count) => count + 1)
  }

  const retry = async (turn: Turn) => {
    try {
      // A run picked up from the history shows the shortened copy of its request; the composer needs all of it.
      setText(turn.promptTruncated && turn.jobId ? await getJobPrompt(turn.jobId) : turn.prompt)
      setChosenTask(turn.task)
    } catch (error) {
      toast.error(errorMessage(error))
    }
  }

  const jobCancellable = busy && job.run.jobId !== null && job.run.stage !== 'applying'

  const older = jobs.data && jobs.data.total > jobs.data.items.length && size < MAX_HISTORY

  return (
    <>
      {canEdit && (
        <div className="shrink-0 px-4 pt-2 empty:hidden">
          <QuotaBanner />
        </div>
      )}
      <div
        ref={scroller}
        className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto px-4 py-4"
        data-testid="ai-scroller"
        onScroll={(event) => {
          const element = event.currentTarget
          pinned.current = element.scrollHeight - element.scrollTop - element.clientHeight < 48
        }}
      >
        {older && (
          <Button
            variant="link"
            size="sm"
            className="h-auto self-center p-0 text-xs"
            data-testid="ai-history-more"
            disabled={jobs.isFetching}
            onClick={() => {
              pinned.current = false
              setSize(Math.min(size + HISTORY_PAGE, MAX_HISTORY))
            }}
          >
            {chat.older}
          </Button>
        )}
        {jobs.isPending && items.length === 0 && !writing ? (
          <p className="text-muted-foreground flex items-center justify-center gap-2 pt-6 text-xs">
            <Spinner className="size-3.5" />
            {chat.loading}
          </p>
        ) : (
          <>
            {jobs.isError && <p className="text-destructive text-center text-xs">{chat.loadFailed}</p>}
            {(items.length > 0 || !writing) && (
              <AiThread
                items={items}
                currentUserId={session.data?.id ?? null}
                memberEmails={memberEmails}
                newestBatchId={batches[0]?.id ?? null}
                canUndo={canEdit && !busy}
                undoing={restore.isPending}
                onUndo={(batch) => void undo(batch)}
                onRetry={(turn) => void retry(turn)}
                onApprove={(diagrams) => {
                  approvedHere.current = jobId
                  void job.approve(diagrams)
                }}
                onDiscard={() => void job.discard()}
                editKind={task === 'edit' ? activeDiagram?.type : undefined}
                onStarter={
                  canEdit && !busy
                    ? (starter) => {
                        if (text.trim() && !window.confirm(messages.ai.chat.replaceDraft)) return
                        setText(starter + ' ')
                        setLanguage(null)
                        setFromDraft(false)
                        setConfirm(null)
                        setFocusRequest((count) => count + 1)
                      }
                    : undefined
                }
                onExample={
                  canEdit && !busy
                    ? (example) => {
                        if (text.trim() && !window.confirm(messages.ai.chat.replaceDraft)) return
                        setFromDraft(false)
                        setConfirm(null)
                        setFocusRequest((count) => count + 1)
                        setText(example.requirements)
                        setLanguage(example.language)
                        setChosenTask('generate')
                      }
                    : undefined
                }
              />
            )}
            {writing && (
              <RequirementsWriter
                session={writer.session}
                canAct={!busy}
                onAnswer={(answers) => void writer.answer(answers)}
                onSkipQuestions={() => void writer.answer([])}
                onDirect={() => requestGenerate(writer.session.original, writer.session.language)}
                onUseDraft={(draft) => requestGenerate(draft, writer.session.language)}
                onEditDraft={editDraft}
              />
            )}
          </>
        )}
      </div>
      <div className="max-h-[70%] shrink-0 overflow-y-auto border-t p-3">
        {canEdit ? (
          <AiComposer
            text={text}
            onTextChange={(value) => {
              setText(value)
              setLanguage(null)
              if (value.trim() === '') setFromDraft(false)
            }}
            task={task}
            onTaskChange={setChosenTask}
            activeDiagram={activeDiagram}
            busy={busy || writer.busy}
            cancellable={writer.busy || jobCancellable}
            onCancel={writer.busy ? writer.stop : () => void job.cancel()}
            stopLabel={writer.busy ? messages.ai.writer.stop : undefined}
            targets={targets}
            onTargetsChange={setTargets}
            placement={placement}
            onPlacementChange={setPlacement}
            confirming={confirm !== null}
            onConfirm={() => confirm && requestGenerate(confirm.prompt, confirm.language, true)}
            onDismissConfirm={() => setConfirm(null)}
            viaWriter={isShortRequest(text) && !fromDraft}
            onGenerate={submitGenerate}
            onGenerateDirect={(prompt) => requestGenerate(prompt, language ?? languageOf(prompt))}
            onEdit={(prompt, diagram) => void edit(prompt, diagram)}
            focusRequest={focusRequest}
          />
        ) : (
          <p className="text-muted-foreground flex gap-2 text-xs">
            <Eye className="mt-px size-3.5 shrink-0" aria-hidden />
            {messages.ai.viewerHint}
          </p>
        )}
      </div>
      <RestoreChoiceDialog
        open={undoTarget !== null}
        title={messages.ai.undoTitle}
        description={messages.ai.undoConfirm}
        busy={restore.isPending}
        onChoose={(save) => undoTarget !== null && void undoTo(undoTarget, save)}
        onCancel={() => setUndoTarget(null)}
      />
    </>
  )
}

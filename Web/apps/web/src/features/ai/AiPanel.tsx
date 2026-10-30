import { useQueryClient } from '@tanstack/react-query'
import type { DiagramInfo } from '@uml/diagram-core'
import { Loader2, Sparkles, X } from 'lucide-react'
import { useEffect, useId, useState } from 'react'
import { toast } from 'sonner'
import { useSession } from '@/features/auth'
import { useAiBatches, useCollab, type AiBatch } from '@/features/collab'
import { listSnapshots, useRestoreSnapshot } from '@/features/snapshots'
import { QuotaBanner } from '@/features/stats'
import { messages } from '@/messages/vi'
import { errorMessage } from '@/shared/api/error-message'
import { queryKeys } from '@/shared/api/query-keys'
import { Button } from '@/shared/ui/button'
import { Checkbox } from '@/shared/ui/checkbox'
import { Label } from '@/shared/ui/label'
import { NativeSelect } from '@/shared/ui/native-select'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/shared/ui/tabs'
import { Textarea } from '@/shared/ui/textarea'
import { AiActivity } from './AiActivity'
import type { DiagramKind } from './api'
import { FEW_SHOT_EXAMPLES } from './few-shot'
import { JobHistory } from './JobHistory'
import { planNewTabs, planReplace, removeUnusedTabs, type GeneratePlan, type Placement } from './generate-plan'
import { useAiJob, type AiRun } from './use-ai-job'

/** Same limit as the AI service: a longer text is refused there, never cut. */
export const MAX_PROMPT_CHARS = 8000

const VIETNAMESE = /[ăâđêôơưàáạảãằắặẳẵầấậẩẫèéẹẻẽềếệểễìíịỉĩòóọỏõồốộổỗờớợởỡùúụủũừứựửữỳýỵỷỹ]/i
const languageOf = (text: string): 'vi' | 'en' => (VIETNAMESE.test(text) ? 'vi' : 'en')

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
      className="bg-card animate-in fade-in slide-in-from-right-8 my-2 mr-2 flex w-[22rem] shrink-0 flex-col gap-3 overflow-y-auto rounded-tl-[30px] rounded-tr-xl rounded-br-xl rounded-bl-xl border p-4 shadow-xl shadow-slate-900/10 duration-300 ease-[cubic-bezier(0.4,0,0.2,1)] [&[hidden]]:hidden"
    >
      <div className="-mx-4 -mt-4 flex items-center justify-between gap-2 rounded-tl-[30px] rounded-tr-xl border-b bg-gradient-to-r from-brand-500/10 to-transparent px-4 py-3">
        <h2 className="flex items-center gap-2 text-sm font-semibold">
          <span className="from-brand-500 to-brand-700 grid size-7 place-items-center rounded-full bg-gradient-to-br text-white shadow-sm">
            <Sparkles className="size-3.5" aria-hidden />
          </span>
          {messages.ai.title}
        </h2>
        <Button variant="ghost" size="icon-sm" aria-label={messages.ai.closePanel} onClick={onClose}>
          <X />
        </Button>
      </div>
      {projectId ? (
        <ProjectAi
          projectId={projectId}
          activeDiagram={activeDiagram}
          onShowDiagram={onShowDiagram}
          onGenerated={onGenerated}
        />
      ) : (
        <p className="text-muted-foreground text-xs">{messages.ai.projectOnly}</p>
      )}
    </aside>
  )
}

type ProjectAiProps = Omit<AiPanelProps, 'onClose' | 'projectId' | 'open'> & { projectId: string }

function ProjectAi({ projectId, activeDiagram, onShowDiagram, onGenerated }: ProjectAiProps) {
  const { doc, role } = useCollab()
  const canEdit = role !== 'viewer'
  const session = useSession()
  const batches = useAiBatches(doc)
  const job = useAiJob()
  const restore = useRestoreSnapshot(projectId)
  const busy = job.run.status === 'starting' || job.run.status === 'running'
  const queryClient = useQueryClient()
  const { jobId, final } = job.run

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

  const undo = async (batch: AiBatch) => {
    try {
      const snapshot = (await listSnapshots(projectId)).find(
        (candidate) => candidate.reason === 'before_ai' && candidate.jobId === batch.jobId,
      )
      if (!snapshot) {
        toast.error(messages.ai.undoUnavailable)
        return
      }
      await restore.mutateAsync(snapshot.id)
      toast.success(messages.ai.undone)
    } catch (error) {
      toast.error(errorMessage(error))
    }
  }

  return (
    <>
      {canEdit && <QuotaBanner />}
      {canEdit ? (
        <Tabs defaultValue="generate" className="gap-3">
          <TabsList className="w-full">
            <TabsTrigger value="generate" disabled={busy} data-testid="ai-tab-generate">
              {messages.ai.tabs.generate}
            </TabsTrigger>
            <TabsTrigger value="edit" disabled={busy} data-testid="ai-tab-edit">
              {messages.ai.tabs.edit}
            </TabsTrigger>
          </TabsList>
          <TabsContent value="generate">
            <GenerateForm
              projectId={projectId}
              activeDiagram={activeDiagram}
              busy={busy}
              start={job.start}
              onShowDiagram={onShowDiagram}
              onGenerated={onGenerated}
            />
          </TabsContent>
          <TabsContent value="edit">
            <EditForm projectId={projectId} activeDiagram={activeDiagram} busy={busy} start={job.start} />
          </TabsContent>
        </Tabs>
      ) : (
        <p className="text-muted-foreground text-xs">{messages.ai.viewerHint}</p>
      )}
      <Progress run={job.run} onCancel={() => void job.cancel()} />
      <AiActivity
        batches={batches}
        currentUserId={session.data?.id ?? null}
        canUndo={canEdit && !busy}
        undoing={restore.isPending}
        onUndo={(batch) => void undo(batch)}
      />
      <JobHistory projectId={projectId} />
    </>
  )
}

type FormProps = {
  projectId: string
  activeDiagram?: DiagramInfo
  busy: boolean
  start: ReturnType<typeof useAiJob>['start']
}

function PromptField({
  id,
  label,
  placeholder,
  value,
  onChange,
  disabled,
  testId,
}: {
  id: string
  label: string
  placeholder: string
  value: string
  onChange: (value: string) => void
  disabled: boolean
  testId: string
}) {
  const tooLong = value.length > MAX_PROMPT_CHARS
  return (
    <div className="flex flex-col gap-1">
      <Label htmlFor={id} className="text-xs">
        {label}
      </Label>
      <Textarea
        id={id}
        rows={6}
        value={value}
        disabled={disabled}
        placeholder={placeholder}
        aria-invalid={tooLong}
        data-testid={testId}
        className="min-h-24 text-xs"
        onChange={(event) => onChange(event.target.value)}
      />
      <p className={tooLong ? 'text-destructive text-[11px]' : 'text-muted-foreground text-[11px]'}>
        {messages.ai.characters(value.length, MAX_PROMPT_CHARS)}
      </p>
    </div>
  )
}

function GenerateForm({
  projectId,
  activeDiagram,
  busy,
  start,
  onShowDiagram,
  onGenerated,
}: FormProps & Pick<AiPanelProps, 'onShowDiagram' | 'onGenerated'>) {
  const { doc } = useCollab()
  const id = useId()
  const [prompt, setPrompt] = useState('')
  const [language, setLanguage] = useState<'vi' | 'en' | null>(null)
  const [targets, setTargets] = useState<Record<DiagramKind, boolean>>({ usecase: true, class: true })
  const [placement, setPlacement] = useState<Placement>('replace')
  const [confirming, setConfirming] = useState(false)
  const chosen = (['usecase', 'class'] as const).filter((kind) => targets[kind])
  const ready = !busy && prompt.trim().length > 0 && prompt.length <= MAX_PROMPT_CHARS && chosen.length > 0

  const run = async (confirmed: boolean) => {
    let plan: GeneratePlan
    if (placement === 'replace') {
      plan = planReplace(doc, chosen, activeDiagram?.id)
      if (plan.overwrites.length > 0 && !confirmed) {
        setConfirming(true)
        return
      }
    } else {
      plan = planNewTabs(doc, chosen)
    }
    setConfirming(false)
    const result = await start({
      projectId,
      task: 'generate',
      prompt: prompt.trim(),
      language: language ?? languageOf(prompt),
      targets: chosen,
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

  return (
    <form
      className="flex flex-col gap-3"
      data-testid="ai-generate-form"
      onSubmit={(event) => {
        event.preventDefault()
        void run(false)
      }}
    >
      <p className="text-muted-foreground text-[11px]">{messages.ai.description}</p>
      <div className="flex flex-col gap-1">
        <Label htmlFor={`${id}-examples`} className="text-xs">
          {messages.ai.examples}
        </Label>
        <NativeSelect
          id={`${id}-examples`}
          value=""
          disabled={busy}
          data-testid="ai-examples"
          className="text-xs"
          onChange={(event) => {
            const example = FEW_SHOT_EXAMPLES.find((candidate) => candidate.id === event.target.value)
            if (!example) return
            setPrompt(example.requirements)
            setLanguage(example.language)
          }}
        >
          <option value="">{messages.ai.examplesPlaceholder}</option>
          {FEW_SHOT_EXAMPLES.map((example) => (
            <option key={example.id} value={example.id}>
              {messages.ai.exampleLabel(example.domain)}
            </option>
          ))}
        </NativeSelect>
      </div>
      <PromptField
        id={`${id}-prompt`}
        label={messages.ai.requirementsLabel}
        placeholder={messages.ai.requirementsPlaceholder}
        value={prompt}
        disabled={busy}
        testId="ai-prompt"
        onChange={(value) => {
          setPrompt(value)
          setLanguage(null)
        }}
      />
      <fieldset className="flex flex-col gap-1.5" disabled={busy}>
        <legend className="mb-1 text-xs font-medium">{messages.ai.targets}</legend>
        {(['usecase', 'class'] as const).map((kind) => (
          <label key={kind} className="flex items-center gap-2 text-xs">
            <Checkbox
              checked={targets[kind]}
              data-testid={`ai-target-${kind}`}
              onCheckedChange={(checked) => {
                setTargets({ ...targets, [kind]: checked === true })
                setConfirming(false)
              }}
            />
            {kind === 'usecase' ? messages.ai.targetUsecase : messages.ai.targetClass}
          </label>
        ))}
      </fieldset>
      <fieldset className="flex flex-col gap-1.5" disabled={busy}>
        <legend className="mb-1 text-xs font-medium">{messages.ai.placement}</legend>
        {(['replace', 'new-tabs'] as const).map((value) => (
          <label key={value} className="flex items-center gap-2 text-xs">
            <input
              type="radio"
              name={`${id}-placement`}
              value={value}
              checked={placement === value}
              data-testid={`ai-placement-${value}`}
              onChange={() => {
                setPlacement(value)
                setConfirming(false)
              }}
            />
            {value === 'replace' ? messages.ai.placementReplace : messages.ai.placementNewTabs}
          </label>
        ))}
      </fieldset>
      {confirming ? (
        <div className="flex flex-col gap-2 rounded-md border p-2" data-testid="ai-confirm-replace">
          <p className="text-xs">{messages.ai.confirmReplace}</p>
          <div className="flex gap-2">
            <Button size="sm" data-testid="ai-confirm-replace-yes" onClick={() => void run(true)} type="button">
              {messages.ai.generate}
            </Button>
            <Button size="sm" variant="ghost" type="button" onClick={() => setConfirming(false)}>
              {messages.ai.cancel}
            </Button>
          </div>
        </div>
      ) : (
        <Button type="submit" size="sm" disabled={!ready} data-testid="ai-generate">
          <Sparkles /> {messages.ai.generate}
        </Button>
      )}
    </form>
  )
}

function EditForm({ projectId, activeDiagram, busy, start }: FormProps) {
  const id = useId()
  const [instruction, setInstruction] = useState('')
  const ready =
    !busy && activeDiagram !== undefined && instruction.trim().length > 0 && instruction.length <= MAX_PROMPT_CHARS

  const run = async () => {
    if (!activeDiagram) return
    const result = await start({
      projectId,
      task: 'edit',
      prompt: instruction.trim(),
      language: languageOf(instruction),
      diagramId: activeDiagram.id,
    })
    if (result.status === 'succeeded') setInstruction('')
  }

  return (
    <form
      className="flex flex-col gap-3"
      data-testid="ai-edit-form"
      onSubmit={(event) => {
        event.preventDefault()
        void run()
      }}
    >
      <p className="text-muted-foreground text-[11px]">
        {activeDiagram ? messages.ai.editDescription(activeDiagram.name) : messages.ai.noActiveDiagram}
      </p>
      <PromptField
        id={`${id}-instruction`}
        label={messages.ai.instructionLabel}
        placeholder={messages.ai.instructionPlaceholder}
        value={instruction}
        disabled={busy || !activeDiagram}
        testId="ai-instruction"
        onChange={setInstruction}
      />
      <Button type="submit" size="sm" disabled={!ready} data-testid="ai-edit">
        <Sparkles /> {messages.ai.edit}
      </Button>
    </form>
  )
}

function stageLabel(run: AiRun): string | null {
  if (run.status === 'starting') return messages.ai.stages.queued
  if (!run.stage) return null
  if (run.stage === 'repairing') return messages.ai.stages.repairing(run.attempt ?? 1)
  return messages.ai.stages[run.stage]
}

function Progress({ run, onCancel }: { run: AiRun; onCancel: () => void }) {
  if (run.status === 'idle') return null
  const running = run.status === 'starting' || run.status === 'running'
  const lintCount = run.error?.lintErrors?.length ?? 0
  return (
    <div
      role="status"
      aria-live="polite"
      data-testid="ai-progress"
      data-status={run.status}
      data-stage={run.stage ?? ''}
      className="flex flex-col gap-1 rounded-md border p-2 text-xs"
    >
      <div className="flex items-center justify-between gap-2">
        <span className="flex items-center gap-1.5">
          {running && <Loader2 className="size-3.5 animate-spin" aria-hidden />}
          {stageLabel(run)}
        </span>
        {running && run.jobId && run.stage !== 'applying' && (
          <Button size="sm" variant="ghost" data-testid="ai-cancel" onClick={onCancel}>
            {messages.ai.cancel}
          </Button>
        )}
      </div>
      {run.problem && (
        <p className="text-destructive" data-testid="ai-problem" data-code={run.error?.code ?? ''}>
          {run.problem}
        </p>
      )}
      {lintCount > 0 && <p className="text-muted-foreground">{messages.ai.lintErrorsCount(lintCount)}</p>}
      {run.status === 'succeeded' && run.warningCount > 0 && (
        <p className="text-muted-foreground" data-testid="ai-warnings">
          {messages.ai.warningsCount(run.warningCount)}
        </p>
      )}
    </div>
  )
}

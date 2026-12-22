import { Upload } from 'lucide-react'
import { useRef, useState, type ChangeEvent } from 'react'
import { toast } from 'sonner'
import { useCollab } from '@/features/collab'
import { messages } from '@/messages'
import { Button } from '@/shared/ui/button'
import { Hint } from '@/shared/ui/hint'
import { Spinner } from '@/shared/ui/spinner'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/shared/ui/dialog'
import {
  applyImport,
  ImportError,
  planImport,
  type ImportPlan,
  type ImportProblem,
  type ImportResult,
} from './import-file'

export type ImportButtonProps = { onImported: (result: ImportResult) => void }

/** What the dialog is showing: a file that cannot be applied, or one that can but is worth a second look. */
type Review =
  | { kind: 'blocked'; fileName: string; message: string; problems: readonly ImportProblem[] }
  | { kind: 'confirm'; fileName: string; plan: ImportPlan }

const SHOWN_PROBLEMS = 8
/** Nothing legitimate comes close: the largest dataset sample is a few dozen kB. A guard against freezing the tab. */
const MAX_FILE_BYTES = 5 * 1024 * 1024

/**
 * Reads a diagram file into the document (F10). A file whose schema is broken is refused and listed; a file that is
 * only incomplete — lint has something to say, but it can be drawn — is offered with its problems, because importing
 * a draft and fixing it in the editor is the point.
 */
export function ImportButton({ onImported }: ImportButtonProps) {
  const { doc, role } = useCollab()
  // A viewer must not write even locally: the server drops the update and only acknowledges what it applied (KI-033).
  const canEdit = role !== 'viewer'
  const fileInput = useRef<HTMLInputElement>(null)
  const [busy, setBusy] = useState(false)
  const [review, setReview] = useState<Review | null>(null)

  const run = (plan: ImportPlan, fileName: string) => {
    setReview(null)
    try {
      onImported(applyImport(doc, plan))
      toast.success(`${messages.import.done(plan.diagrams.length)} · ${fileName}`)
    } catch (error) {
      toast.error(messages.import.failed)
      console.error(error)
    }
  }

  const handleFile = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    // Cleared before anything can fail, so the same file can be picked again after a refusal.
    event.target.value = ''
    if (!file || !canEdit) return
    if (file.size > MAX_FILE_BYTES) {
      setReview({ kind: 'blocked', fileName: file.name, message: messages.import.tooLarge, problems: [] })
      return
    }
    setBusy(true)
    try {
      const plan = await planImport(await file.text())
      if (plan.warnings.length > 0) setReview({ kind: 'confirm', fileName: file.name, plan })
      else run(plan, file.name)
    } catch (error) {
      if (error instanceof ImportError) {
        setReview({ kind: 'blocked', fileName: file.name, message: error.message, problems: error.problems })
      } else {
        toast.error(messages.app.unexpectedError)
        console.error(error)
      }
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <input
        ref={fileInput}
        type="file"
        accept=".json,application/json"
        className="hidden"
        data-testid="import-input"
        onChange={(event) => void handleFile(event)}
      />
      <Hint label={canEdit ? `${messages.import.menu} — ${messages.import.hint}` : messages.collab.viewerHint}>
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label={messages.import.menu}
          disabled={busy || !canEdit}
          data-testid="import-open"
          onClick={() => fileInput.current?.click()}
        >
          {busy ? <Spinner /> : <Upload />}
        </Button>
      </Hint>
      <Dialog open={review !== null} onOpenChange={(open) => !open && setReview(null)}>
        <DialogContent className="sm:max-w-xl">
          {review?.kind === 'blocked' && (
            <>
              <DialogHeader>
                <DialogTitle>{messages.import.blockedTitle}</DialogTitle>
                <DialogDescription>
                  {review.fileName} — {review.message}
                </DialogDescription>
              </DialogHeader>
              <ProblemList problems={review.problems} />
              <DialogFooter>
                <Button variant="outline" onClick={() => setReview(null)}>
                  {messages.import.close}
                </Button>
              </DialogFooter>
            </>
          )}
          {review?.kind === 'confirm' && (
            <>
              <DialogHeader>
                <DialogTitle>{messages.import.warningTitle}</DialogTitle>
                <DialogDescription>
                  {messages.import.warningIntro(review.plan.warnings.length)}{' '}
                  {review.plan.target === 'document'
                    ? messages.import.replaceDocument(review.plan.diagrams.length)
                    : messages.import.replaceDiagram(review.plan.diagrams[0]?.name ?? '')}
                </DialogDescription>
              </DialogHeader>
              <ProblemList problems={review.plan.warnings} />
              <DialogFooter>
                <Button variant="ghost" onClick={() => setReview(null)}>
                  {messages.import.cancel}
                </Button>
                <Button data-testid="import-confirm" onClick={() => run(review.plan, review.fileName)}>
                  {messages.import.confirm}
                </Button>
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>
    </>
  )
}

function ProblemList({ problems }: { problems: readonly ImportProblem[] }) {
  const shown = problems.slice(0, SHOWN_PROBLEMS)
  return (
    <div className="max-h-64 overflow-y-auto">
      <ul className="divide-y rounded-lg border text-sm" data-testid="import-problems">
        {shown.map((problem, index) => (
          <li key={`${problem.code}-${problem.path}-${index}`} className="px-3 py-2 break-words">
            <span className="font-mono text-xs font-medium">
              {problem.diagram && `${problem.diagram} · `}
              {problem.code}
            </span>{' '}
            <span className="text-muted-foreground font-mono text-xs">{problem.path}</span>
            <p>{problem.message}</p>
          </li>
        ))}
      </ul>
      {problems.length > shown.length && (
        <p className="text-muted-foreground pt-2 text-xs">{messages.import.more(problems.length - shown.length)}</p>
      )}
    </div>
  )
}

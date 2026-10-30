import { MousePointerClick, Sparkles, X } from 'lucide-react'
import { useEffect, useId } from 'react'
import type { DiagramType } from '@uml/diagram-core'
import { messages } from '@/messages'
import { Button } from '@/shared/ui/button'
import { useEditorStore } from '../editor-store'

/**
 * What to do with an empty diagram. An editor first gets a getting-started guide that dims the canvas until it is
 * closed (the X, the start button, Esc, a click beside it, or simply dragging an element from the palette over it —
 * the drop still reaches the canvas, which listens on the element around this one). Once closed, only a small line
 * remains that can bring the guide back. `export-exclude` keeps all of it out of an exported picture.
 */
export function EmptyDiagramHint({ type, canEdit }: { type: DiagramType; canEdit: boolean }) {
  const dismissed = useEditorStore((state) => state.tutorialDismissed)
  const setDismissed = useEditorStore((state) => state.setTutorialDismissed)

  if (!canEdit) {
    return (
      <p
        data-testid="empty-diagram"
        className="export-exclude pointer-events-none absolute inset-x-0 top-1/3 text-center text-sm text-muted-foreground"
      >
        {messages.diagram.emptyCanvasViewer}
      </p>
    )
  }

  if (dismissed) {
    return (
      <div
        data-testid="empty-diagram"
        className="export-exclude pointer-events-none absolute inset-x-0 top-5 flex justify-center px-6"
      >
        <p className="bg-card/90 flex items-center gap-2 rounded-full border px-3 py-1 text-xs text-muted-foreground shadow-sm backdrop-blur-sm">
          {messages.diagram.emptyCanvas}
          <button
            type="button"
            className="text-brand-600 dark:text-brand-300 pointer-events-auto font-medium hover:underline"
            data-testid="reopen-tutorial"
            onClick={() => setDismissed(false)}
          >
            {messages.diagram.onboardingReopen}
          </button>
        </p>
      </div>
    )
  }

  return <GettingStarted type={type} onClose={() => setDismissed(true)} />
}

function GettingStarted({ type, onClose }: { type: DiagramType; onClose: () => void }) {
  const titleId = useId()

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [onClose])

  return (
    <div
      data-testid="empty-diagram"
      className="export-exclude animate-in fade-in-0 absolute inset-0 z-20 grid place-items-center bg-slate-950/40 p-6 backdrop-blur-[3px] duration-200"
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
      onDragEnter={onClose}
    >
      <section
        role="dialog"
        aria-labelledby={titleId}
        className="bg-card animate-in zoom-in-95 fade-in-0 relative flex w-full max-w-md flex-col gap-4 rounded-2xl border p-6 text-sm shadow-2xl duration-200"
      >
        <Button
          variant="ghost"
          size="icon-sm"
          className="absolute top-3 right-3"
          aria-label={messages.diagram.onboardingClose}
          title={messages.diagram.onboardingClose}
          data-testid="close-tutorial"
          onClick={onClose}
        >
          <X />
        </Button>
        <header className="flex items-center gap-3 pr-8">
          <span
            aria-hidden
            className="from-brand-500 to-brand-700 grid size-9 shrink-0 place-items-center rounded-xl bg-gradient-to-br text-white shadow-sm"
          >
            <MousePointerClick className="size-4.5" />
          </span>
          <div>
            <h2 id={titleId} className="text-base font-semibold">
              {messages.diagram.onboardingTitle}
            </h2>
            <p className="text-xs text-muted-foreground">{messages.diagram.onboardingIntro}</p>
          </div>
        </header>
        <ol className="flex flex-col gap-2.5">
          {messages.diagram.onboardingSteps[type].map((step, index) => (
            <li key={step} className="flex gap-3">
              <span
                aria-hidden
                className="bg-brand-50 text-brand-700 dark:bg-brand-900/60 dark:text-brand-200 grid size-6 shrink-0 place-items-center rounded-full text-xs font-semibold"
              >
                {index + 1}
              </span>
              <span className="pt-0.5 text-[13px] leading-snug">{step}</span>
            </li>
          ))}
        </ol>
        <div className="bg-muted/60 flex flex-col gap-1.5 rounded-lg px-3 py-2.5 text-xs text-muted-foreground">
          <p>{messages.diagram.onboardingImport}</p>
          <p className="flex items-start gap-1.5">
            <Sparkles className="text-brand-500 mt-px size-3.5 shrink-0" />
            {messages.diagram.onboardingAi}
          </p>
        </div>
        <Button className="self-end" data-testid="start-drawing" onClick={onClose} autoFocus>
          {messages.diagram.onboardingStart}
        </Button>
      </section>
    </div>
  )
}

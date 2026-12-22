import type { DiagramType } from '@uml/diagram-core'
import { Sparkles, X } from 'lucide-react'
import { useEffect, useId } from 'react'
import { messages } from '@/messages'
import { Button } from '@/shared/ui/button'
import { IconButton } from '@/shared/ui/icon-button'
import { useEditorStore } from '../editor-store'
import { DiagramGlyph } from '../palette/UmlGlyph'

/**
 * What to do with an empty diagram. An editor first gets a getting-started card in the middle of the canvas; the
 * canvas around it keeps working, and the card goes with the first element, with its X or with Esc. Once closed, only
 * a small line remains that can bring it back. `export-exclude` keeps all of it out of an exported picture.
 */
export function EmptyDiagramHint({ type, canEdit }: { type: DiagramType; canEdit: boolean }) {
  const dismissed = useEditorStore((state) => state.tutorialDismissed)
  const setDismissed = useEditorStore((state) => state.setTutorialDismissed)

  if (!canEdit) {
    return (
      <p
        data-testid="empty-diagram"
        className="export-exclude text-muted-foreground pointer-events-none absolute inset-x-0 top-1/3 px-6 text-center text-sm"
      >
        {messages.diagram.emptyCanvasViewer}
      </p>
    )
  }

  if (dismissed) {
    return (
      <div
        data-testid="empty-diagram"
        className="export-exclude pointer-events-none absolute inset-x-0 top-4 flex justify-center px-6"
      >
        <p className="bg-card text-muted-foreground flex items-center gap-2 rounded-lg border px-3 py-1.5 text-xs shadow-sm">
          {messages.diagram.emptyCanvas}
          <button
            type="button"
            className="text-primary focus-visible:ring-ring pointer-events-auto rounded-sm font-medium outline-none hover:underline focus-visible:ring-2"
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
      className="export-exclude pointer-events-none absolute inset-0 z-10 flex overflow-y-auto p-4"
      onDragEnter={onClose}
    >
      <section
        role="dialog"
        aria-labelledby={titleId}
        className="bg-card animate-in fade-in-0 pointer-events-auto relative m-auto flex w-full max-w-md flex-col gap-4 rounded-xl border p-5 text-sm shadow-md duration-200 motion-reduce:animate-none"
      >
        <IconButton
          size="icon-sm"
          label={messages.diagram.onboardingClose}
          className="absolute top-3 right-3"
          data-testid="close-tutorial"
          onClick={onClose}
        >
          <X />
        </IconButton>
        <header className="flex items-center gap-3 pr-8">
          <span
            aria-hidden
            className="bg-accent text-accent-foreground grid size-9 shrink-0 place-items-center rounded-lg"
          >
            <DiagramGlyph type={type} className="size-5" />
          </span>
          <div>
            <h2 id={titleId} className="font-semibold">
              {messages.diagram.onboardingTitle}
            </h2>
            <p className="text-muted-foreground text-xs">{messages.diagram.onboardingIntro}</p>
          </div>
        </header>
        <ol className="flex flex-col gap-2.5">
          {messages.diagram.onboardingSteps[type].map((step, index) => (
            <li key={step} className="flex gap-3">
              <span
                aria-hidden
                className="bg-secondary text-muted-foreground grid size-5 shrink-0 place-items-center rounded-full text-xs font-semibold"
              >
                {index + 1}
              </span>
              <span className="text-[13px] leading-snug">{step}</span>
            </li>
          ))}
        </ol>
        <div className="text-muted-foreground flex flex-col gap-1.5 border-t pt-3 text-xs">
          <p className="flex items-start gap-1.5">
            <Sparkles aria-hidden className="text-ai-text mt-px size-3.5 shrink-0" />
            {messages.diagram.onboardingAi}
          </p>
          <p>{messages.diagram.onboardingImport}</p>
        </div>
        <Button className="self-end" data-testid="start-drawing" onClick={onClose}>
          {messages.diagram.onboardingStart}
        </Button>
      </section>
    </div>
  )
}

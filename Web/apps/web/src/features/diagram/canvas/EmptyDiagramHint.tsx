import { Keyboard } from 'lucide-react'
import type { DiagramType } from '@uml/diagram-core'
import { messages } from '@/messages/vi'
import { Button } from '@/shared/ui/button'
import { useEditorStore } from '../editor-store'

/**
 * What to do with an empty diagram. It floats over the canvas, so it lets pointer events through (dropping an
 * element from the palette has to work anywhere) except on the one button it offers. `export-exclude` keeps it out
 * of an exported picture, which matters only for the moment between the first element and the next render.
 */
export function EmptyDiagramHint({ type, canEdit }: { type: DiagramType; canEdit: boolean }) {
  const openShortcuts = useEditorStore((state) => state.setShortcutsOpen)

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

  return (
    <div
      data-testid="empty-diagram"
      className="export-exclude pointer-events-none absolute inset-x-0 top-1/4 flex justify-center px-6"
    >
      <div className="bg-card/90 border-brand-200 dark:border-brand-800 flex max-w-md flex-col gap-2 rounded-xl border border-dashed p-5 text-sm shadow-sm backdrop-blur-sm">
        <h2 className="font-semibold">{messages.diagram.onboardingTitle}</h2>
        <ol className="flex list-decimal flex-col gap-1.5 pl-4 text-xs text-muted-foreground">
          {messages.diagram.onboardingSteps[type].map((step) => (
            <li key={step}>{step}</li>
          ))}
        </ol>
        <p className="text-xs text-muted-foreground">{messages.diagram.onboardingImport}</p>
        <Button
          type="button"
          size="xs"
          variant="outline"
          className="pointer-events-auto self-start"
          onClick={() => openShortcuts(true)}
        >
          <Keyboard /> {messages.diagram.onboardingShortcuts}
        </Button>
      </div>
    </div>
  )
}

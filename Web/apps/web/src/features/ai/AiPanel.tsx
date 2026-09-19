import { Sparkles } from 'lucide-react'
import { useId } from 'react'
import { messages } from '@/messages/vi'
import { Label } from '@/shared/ui/label'
import { Button } from '@/shared/ui/button'
import { Textarea } from '@/shared/ui/textarea'

/**
 * Where generating a diagram from requirements will live (F5). Nothing behind it exists yet — the AI service, the
 * prompt templates and the fine-tuned model are the work of W7 — so every control is disabled and the panel says
 * so. It is shown now because the shape of the editor is part of what W6 delivers, and because an empty space
 * where a promised feature goes is worse than a place holding it.
 */
export function AiPanel() {
  const id = useId()
  return (
    <section
      aria-label={messages.ai.title}
      data-testid="ai-panel"
      className="flex shrink-0 flex-col gap-2 border-t p-3"
    >
      <div className="flex items-center justify-between gap-2">
        <h2 className="flex items-center gap-1.5 text-xs font-semibold">
          <Sparkles className="size-3.5" aria-hidden />
          {messages.ai.title}
        </h2>
        <span className="rounded border border-dashed px-1.5 py-0.5 text-[10px] text-muted-foreground">
          {messages.ai.comingSoon}
        </span>
      </div>
      <p className="text-[11px] text-muted-foreground">{messages.ai.description}</p>
      <Label htmlFor={id} className="sr-only">
        {messages.ai.requirementsLabel}
      </Label>
      <Textarea
        id={id}
        rows={3}
        disabled
        readOnly
        value=""
        placeholder={messages.ai.requirementsPlaceholder}
        className="min-h-16 text-xs"
      />
      <Button type="button" size="sm" variant="outline" disabled title={messages.ai.comingSoon}>
        {messages.ai.generate}
      </Button>
    </section>
  )
}

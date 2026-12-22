import { Sparkles } from 'lucide-react'
import { messages } from '@/messages'
import { Button } from '@/shared/ui/button'
import { useEditorStore } from './editor-store'

/** Opens and closes the assistant beside the canvas. The one violet button of the editor. */
export function AiPanelToggle() {
  const open = useEditorStore((state) => state.aiPanelOpen)
  const setOpen = useEditorStore((state) => state.setAiPanelOpen)
  const label = open ? messages.ai.closePanel : messages.ai.openHint
  return (
    <Button
      variant={open ? 'secondary' : 'ai'}
      aria-pressed={open}
      title={label}
      data-testid="ai-panel-toggle"
      className={open ? 'text-ai-text bg-ai-soft hover:bg-ai-soft' : undefined}
      onClick={() => setOpen(!open)}
    >
      <Sparkles />
      <span className="max-sm:hidden">{messages.ai.title}</span>
      <span className="sm:hidden">{messages.ai.open}</span>
    </Button>
  )
}

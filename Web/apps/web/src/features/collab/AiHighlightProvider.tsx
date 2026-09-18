import { getAiBatches, type YRecord } from '@uml/diagram-core'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { toast } from 'sonner'
import type * as Y from 'yjs'
import { messages } from '@/messages/vi'
import { AiHighlightContext, HIGHLIGHT_MS, NO_HIGHLIGHT } from './ai-highlight-context'
import { isFresh, readBatch, type AiBatch } from './ai-batches'

/**
 * Watches the `aiBatches` map of the document and marks what each new batch touched. Batches that were already in
 * the document when it opened arrive during the first sync; only recent ones are shown, so reopening a project does
 * not replay yesterday's runs.
 */
export function AiHighlightProvider({ doc, children }: { doc: Y.Doc; children: ReactNode }) {
  const [highlighted, setHighlighted] = useState<ReadonlySet<string>>(NO_HIGHLIGHT)
  const active = useRef(new Map<string, AiBatch>())
  const timers = useRef(new Map<string, ReturnType<typeof setTimeout>>())

  useEffect(() => {
    const batches = getAiBatches(doc)
    const running = active.current
    const scheduled = timers.current

    const publish = () => setHighlighted(new Set([...running.values()].flatMap((batch) => batch.keys)))

    const forget = (id: string) => {
      running.delete(id)
      scheduled.delete(id)
      publish()
    }

    const onChange = (event: Y.YMapEvent<YRecord>) => {
      const now = Date.now()
      let added = false
      for (const [id, change] of event.changes.keys) {
        if (change.action === 'delete' || running.has(id)) continue
        const batch = readBatch(id, batches.get(id))
        if (!batch || !isFresh(batch, now)) continue
        running.set(id, batch)
        scheduled.set(
          id,
          setTimeout(() => forget(id), HIGHLIGHT_MS),
        )
        added = true
        toast(messages.ai.applied(batch.keys.length))
      }
      if (added) publish()
    }

    batches.observe(onChange)
    return () => {
      batches.unobserve(onChange)
      for (const timer of scheduled.values()) clearTimeout(timer)
      scheduled.clear()
      running.clear()
    }
  }, [doc])

  return <AiHighlightContext.Provider value={highlighted}>{children}</AiHighlightContext.Provider>
}

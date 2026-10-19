import { RotateCcw } from 'lucide-react'
import { useState } from 'react'
import type { AiBatch } from '@/features/collab'
import { messages } from '@/messages/vi'
import { formatTime } from '@/shared/lib/format-date'
import { Button } from '@/shared/ui/button'
import { changeMessage } from './change-messages'

/** Entries of one batch shown before "show more": a generation easily changes forty elements. */
export const VISIBLE_CHANGES = 8

export type AiActivityProps = {
  batches: AiBatch[]
  currentUserId: string | null
  /** Only the newest batch can be undone, and only by an editor. */
  canUndo: boolean
  undoing: boolean
  onUndo: (batch: AiBatch) => void
}

/**
 * What the AI did in this project, newest first, as every client of the document sees it: each run is a batch the
 * collaboration service wrote into the document together with its change set, so the person who ran the AI and
 * everybody else read the same sentences.
 */
export function AiActivity({ batches, currentUserId, canUndo, undoing, onUndo }: AiActivityProps) {
  return (
    <section aria-label={messages.ai.activity} className="flex shrink-0 flex-col gap-2" data-testid="ai-activity">
      <h3 className="text-xs font-semibold">{messages.ai.activity}</h3>
      {batches.length === 0 ? (
        <p className="text-muted-foreground text-xs">{messages.ai.noActivity}</p>
      ) : (
        <ol className="flex flex-col gap-3">
          {batches.map((batch, index) => (
            <BatchEntry
              key={batch.id}
              batch={batch}
              who={
                batch.userId && batch.userId === currentUserId
                  ? messages.ai.you
                  : messages.ai.member(batch.userId ?? '?')
              }
              undoable={index === 0 && canUndo}
              undoing={undoing}
              onUndo={() => onUndo(batch)}
            />
          ))}
        </ol>
      )}
    </section>
  )
}

type BatchEntryProps = {
  batch: AiBatch
  who: string
  undoable: boolean
  undoing: boolean
  onUndo: () => void
}

function BatchEntry({ batch, who, undoable, undoing, onUndo }: BatchEntryProps) {
  const [expanded, setExpanded] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const shown = expanded ? batch.changeSet : batch.changeSet.slice(0, VISIBLE_CHANGES)
  const hidden = batch.changeSet.length - shown.length

  return (
    <li className="rounded-md border p-2" data-testid="ai-batch" data-job-id={batch.jobId ?? ''}>
      <p className="text-muted-foreground text-[11px]">{messages.ai.batchBy(who, formatTime(batch.at))}</p>
      {batch.changeSet.length === 0 ? (
        <p className="text-xs">{messages.ai.noChanges}</p>
      ) : (
        <ul className="mt-1 flex flex-col gap-0.5">
          {shown.map((change, index) => (
            <li
              key={`${change.diagramId}:${change.ref}:${change.op}:${index}`}
              data-testid="ai-change"
              data-op={change.op}
              data-kind={change.kind}
              data-ref={change.ref}
              data-diagram={change.diagram}
              className="text-xs"
            >
              {changeMessage(change)}
            </li>
          ))}
        </ul>
      )}
      {(hidden > 0 || expanded) && (
        <Button
          variant="link"
          size="sm"
          className="h-auto p-0 text-xs"
          data-testid="ai-changes-toggle"
          onClick={() => setExpanded(!expanded)}
        >
          {expanded ? messages.ai.fewerChanges : messages.ai.moreChanges(hidden)}
        </Button>
      )}
      {undoable && (
        <div className="mt-2 flex flex-wrap items-center gap-2">
          {confirming ? (
            <>
              <p className="text-xs">{messages.ai.undoConfirm}</p>
              <Button
                size="sm"
                variant="destructive"
                disabled={undoing}
                data-testid="ai-undo-confirm"
                onClick={() => {
                  setConfirming(false)
                  onUndo()
                }}
              >
                {messages.ai.undo}
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setConfirming(false)}>
                {messages.ai.cancel}
              </Button>
            </>
          ) : (
            <Button
              size="sm"
              variant="outline"
              disabled={undoing}
              data-testid="ai-undo"
              onClick={() => setConfirming(true)}
            >
              <RotateCcw /> {messages.ai.undo}
            </Button>
          )}
        </div>
      )}
    </li>
  )
}

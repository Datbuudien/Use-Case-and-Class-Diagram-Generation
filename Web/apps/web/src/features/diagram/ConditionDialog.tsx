import { changeRelationType, connect } from '@uml/diagram-core'
import { useState, type FormEvent } from 'react'
import { useCollab } from '@/features/collab'
import { messages } from '@/messages'
import { Button } from '@/shared/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/shared/ui/dialog'
import { Input } from '@/shared/ui/input'
import { runAction } from './actions'
import { useEditorStore, type ConditionRequest } from './editor-store'
import { isBlank } from './naming-hints'

/** Asks for the condition an `extend` relation requires; nothing is written when cancelled. */
export function ConditionDialog() {
  const request = useEditorStore((state) => state.conditionRequest)
  const requestCondition = useEditorStore((state) => state.requestCondition)
  const close = () => requestCondition(null)
  return (
    <Dialog open={request !== null} onOpenChange={(open) => !open && close()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{messages.condition.title}</DialogTitle>
          <DialogDescription>{messages.condition.description}</DialogDescription>
        </DialogHeader>
        {request && <ConditionForm key={JSON.stringify(request)} request={request} onDone={close} />}
      </DialogContent>
    </Dialog>
  )
}

function ConditionForm({ request, onDone }: { request: ConditionRequest; onDone: () => void }) {
  const { doc } = useCollab()
  const [condition, setCondition] = useState('')

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (isBlank(condition)) return
    runAction(() =>
      request.kind === 'connect'
        ? connect(doc, request.diagramId, request.source, request.target, {
            type: 'extend',
            condition,
            ...request.anchors,
          })
        : changeRelationType(doc, request.diagramId, request.edgeKey, 'extend', { condition }),
    )
    onDone()
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      <Input
        autoFocus
        aria-label="condition"
        value={condition}
        onChange={(event) => setCondition(event.target.value)}
      />
      <DialogFooter>
        <Button type="button" variant="outline" onClick={onDone}>
          {messages.condition.cancel}
        </Button>
        <Button type="submit" disabled={isBlank(condition)}>
          {messages.condition.confirm}
        </Button>
      </DialogFooter>
    </form>
  )
}

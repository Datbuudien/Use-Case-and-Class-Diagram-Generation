import type { DiagramInfo } from '@uml/diagram-core'
import { Boxes, Users } from 'lucide-react'
import { messages } from '@/messages/vi'
import { Tabs, TabsList, TabsTrigger } from '@/shared/ui/tabs'

export type DiagramTabsProps = {
  diagrams: readonly DiagramInfo[]
  activeId: string | undefined
  onSelect: (diagramId: string) => void
}

/** One tab per diagram of the project document; switching only changes the view, nothing needs saving. */
export function DiagramTabs({ diagrams, activeId, onSelect }: DiagramTabsProps) {
  return (
    <Tabs value={activeId ?? ''} onValueChange={onSelect}>
      <TabsList aria-label={messages.diagram.tabs}>
        {diagrams.map((diagram) => (
          <TabsTrigger key={diagram.id} value={diagram.id} data-diagram-type={diagram.type}>
            {diagram.type === 'usecase' ? <Users aria-hidden /> : <Boxes aria-hidden />}
            {diagram.name}
          </TabsTrigger>
        ))}
      </TabsList>
    </Tabs>
  )
}

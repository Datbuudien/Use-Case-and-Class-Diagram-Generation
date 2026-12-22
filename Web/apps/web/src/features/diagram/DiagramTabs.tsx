import {
  createDiagram,
  deleteDiagram,
  renameDiagram,
  uniqueName,
  type DiagramInfo,
  type DiagramType,
} from '@uml/diagram-core'
import { ChevronDown, Ellipsis, Pencil, Plus, Trash2 } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { useCollab } from '@/features/collab'
import { messages } from '@/messages'
import { cn } from '@/shared/lib/utils'
import { Button } from '@/shared/ui/button'
import { ConfirmDialog } from '@/shared/ui/confirm-dialog'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/shared/ui/dropdown-menu'
import { Hint } from '@/shared/ui/hint'
import { Tabs, TabsList, TabsTrigger } from '@/shared/ui/tabs'
import { runAction } from './actions'
import { DiagramNameDialog } from './DiagramNameDialog'
import { DiagramGlyph } from './palette/UmlGlyph'

const DIAGRAM_TYPES: readonly DiagramType[] = ['usecase', 'class']
const DEFAULT_NAME: Record<DiagramType, string> = {
  usecase: messages.diagram.defaultUseCaseName,
  class: messages.diagram.defaultClassName,
}

/** From this many tabs on, a list of all of them stands beside the row that no longer shows them all. */
const LISTED_FROM = 5

export type DiagramTabsProps = {
  diagrams: readonly DiagramInfo[]
  activeId: string | undefined
  onSelect: (diagramId: string) => void
}

/**
 * One tab per diagram of the project document; switching only changes the view, nothing needs saving. An editor also
 * adds, renames and deletes diagrams here, each one undoable step in the shared document.
 */
export function DiagramTabs({ diagrams, activeId, onSelect }: DiagramTabsProps) {
  const { doc, undo, role } = useCollab()
  const canEdit = role !== 'viewer'
  const [renaming, setRenaming] = useState<DiagramInfo | null>(null)
  const [deleting, setDeleting] = useState<DiagramInfo | null>(null)
  const strip = useRef<HTMLDivElement>(null)
  const active = diagrams.find((diagram) => diagram.id === activeId)

  // The open tab stays in sight when it is chosen from the list, by the AI, or created at the end of the row.
  useEffect(() => {
    const tab = strip.current?.querySelector<HTMLElement>('[role="tab"][data-state="active"]')
    tab?.scrollIntoView?.({ block: 'nearest', inline: 'nearest' })
  }, [activeId, diagrams.length])

  const create = (type: DiagramType) => {
    undo.stopCapturing()
    const name = uniqueName(
      diagrams.map((diagram) => diagram.name),
      (n) => (n === 1 ? DEFAULT_NAME[type] : `${DEFAULT_NAME[type]} ${n}`),
    )
    const id = runAction(() => createDiagram(doc, { type, name }))
    if (id) onSelect(id)
  }

  const rename = (diagramId: string, name: string) => {
    undo.stopCapturing()
    runAction(() => renameDiagram(doc, diagramId, name))
    setRenaming(null)
  }

  const remove = (diagram: DiagramInfo) => {
    setDeleting(null)
    const at = diagrams.findIndex((candidate) => candidate.id === diagram.id)
    const neighbour = diagrams[at + 1] ?? diagrams[at - 1]
    // Somebody else may have deleted the others while the question was open.
    if (!neighbour) return
    undo.stopCapturing()
    onSelect(neighbour.id)
    runAction(() => {
      deleteDiagram(doc, diagram.id)
      toast.success(messages.diagram.deleted(diagram.name))
    })
  }

  return (
    <div className="flex min-w-0 items-center gap-1">
      <div ref={strip} className="min-w-0 overflow-x-auto [scrollbar-width:none]">
        <Tabs value={activeId ?? ''} onValueChange={onSelect}>
          <TabsList aria-label={messages.diagram.tabs} className="h-8 gap-0.5 bg-transparent p-0">
            {diagrams.map((diagram) => (
              <TabsTrigger
                key={diagram.id}
                value={diagram.id}
                data-diagram-type={diagram.type}
                title={`${diagram.name} — ${messages.diagram.kinds[diagram.type]}`}
                onDoubleClick={() => canEdit && setRenaming(diagram)}
                className={cn(
                  'text-muted-foreground hover:bg-muted h-8 max-w-48 flex-none px-2.5 text-xs transition-colors duration-150',
                  'data-active:bg-accent data-active:text-accent-foreground data-active:shadow-none! dark:data-active:border-transparent dark:data-active:bg-accent dark:data-active:text-accent-foreground',
                )}
              >
                <DiagramGlyph type={diagram.type} className="size-3.5" />
                <span className="truncate">{diagram.name}</span>
              </TabsTrigger>
            ))}
          </TabsList>
        </Tabs>
      </div>
      {diagrams.length >= LISTED_FROM && (
        <DropdownMenu>
          <Hint label={messages.diagram.all}>
            <DropdownMenuTrigger asChild>
              <Button variant="ghost" size="icon-sm" aria-label={messages.diagram.all} data-testid="diagram-list">
                <ChevronDown />
              </Button>
            </DropdownMenuTrigger>
          </Hint>
          <DropdownMenuContent align="end" className="w-64">
            {diagrams.map((diagram) => (
              <DropdownMenuItem
                key={diagram.id}
                className={diagram.id === activeId ? 'font-medium' : undefined}
                onSelect={() => onSelect(diagram.id)}
              >
                <DiagramGlyph type={diagram.type} />
                <span className="truncate">{diagram.name}</span>
              </DropdownMenuItem>
            ))}
          </DropdownMenuContent>
        </DropdownMenu>
      )}
      {canEdit && (
        <>
          {active && (
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button
                  variant="ghost"
                  size="icon-sm"
                  aria-label={messages.diagram.menu(active.name)}
                  title={messages.diagram.menu(active.name)}
                  data-testid="diagram-menu"
                >
                  <Ellipsis />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent className="w-48">
                <DropdownMenuItem data-testid="diagram-rename" onSelect={() => setRenaming(active)}>
                  <Pencil /> {messages.diagram.rename}
                </DropdownMenuItem>
                <DropdownMenuSeparator />
                <DropdownMenuItem
                  variant="destructive"
                  data-testid="diagram-delete"
                  disabled={diagrams.length < 2}
                  title={diagrams.length < 2 ? messages.diagram.deleteLast : undefined}
                  onSelect={() => setDeleting(active)}
                >
                  <Trash2 /> {messages.diagram.delete}
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          )}
          <DropdownMenu>
            <Hint label={messages.diagram.create}>
              <DropdownMenuTrigger asChild>
                <Button
                  variant="ghost"
                  size="icon-sm"
                  aria-label={messages.diagram.create}
                  data-testid="diagram-create"
                >
                  <Plus />
                </Button>
              </DropdownMenuTrigger>
            </Hint>
            <DropdownMenuContent className="w-52">
              {DIAGRAM_TYPES.map((type) => (
                <DropdownMenuItem key={type} data-testid={`diagram-create-${type}`} onSelect={() => create(type)}>
                  <DiagramGlyph type={type} /> {messages.diagram.kinds[type]}
                </DropdownMenuItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>
        </>
      )}
      <DiagramNameDialog diagram={renaming} onClose={() => setRenaming(null)} onRename={rename} />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={messages.diagram.deleteTitle}
        description={messages.diagram.deleteDescription(deleting?.name ?? '')}
        confirmLabel={messages.diagram.deleteConfirm}
        onConfirm={() => deleting && remove(deleting)}
        testId="diagram-delete-confirm"
      />
    </div>
  )
}

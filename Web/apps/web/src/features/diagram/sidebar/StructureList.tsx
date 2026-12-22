import { useMemo } from 'react'
import { messages } from '@/messages'
import { cn } from '@/shared/lib/utils'
import { useDiagramContext } from '../canvas/diagram-context'
import { useFocusElements } from '../canvas/use-focus-elements'
import { useEditorStore } from '../editor-store'
import { useLintReport } from '../lint/lint-context'
import { ElementGlyph } from '../palette/UmlGlyph'
import { SidebarSection } from './SidebarSection'
import { groupElements } from './structure'

/** Every element of the open diagram by kind; a click selects it and brings it into view. It never edits anything. */
export function StructureList() {
  const { snapshot } = useDiagramContext()
  const { byKey } = useLintReport()
  const selected = useEditorStore((state) => state.selection.nodes)
  const leaveSidebar = useEditorStore((state) => state.leaveSidebar)
  const focusElements = useFocusElements()
  const groups = useMemo(() => groupElements(snapshot), [snapshot])

  return (
    <section aria-label={messages.editor.structure} data-testid="structure">
      <SidebarSection
        title={messages.editor.structure}
        count={snapshot.nodes.length}
        storageKey="uml-sidebar-structure"
      >
        {groups.length === 0 && <p className="text-muted-foreground px-1 text-xs">{messages.editor.structureEmpty}</p>}
        <div className="flex flex-col gap-2">
          {groups.map(({ kind, nodes }) => (
            <div key={kind}>
              <h3 className="text-muted-foreground px-1 pb-0.5 text-xs">{messages.editor.groups[kind]}</h3>
              <ul className="flex flex-col gap-px">
                {nodes.map((node) => {
                  const problems = byKey.get(node.key)?.length ?? 0
                  return (
                    <li key={node.key}>
                      <button
                        type="button"
                        aria-current={selected.includes(node.key) || undefined}
                        title={`${node.name} — ${messages.editor.structureHint}`}
                        onClick={() => {
                          focusElements([{ kind: 'node', key: node.key }])
                          leaveSidebar()
                        }}
                        className={cn(
                          'focus-visible:ring-ring flex h-7 w-full items-center gap-2 rounded-md px-2 text-left text-xs outline-none focus-visible:ring-2',
                          selected.includes(node.key)
                            ? 'bg-accent text-accent-foreground font-medium'
                            : 'hover:bg-muted',
                        )}
                      >
                        <ElementGlyph kind={kind} className="text-muted-foreground size-3.5" />
                        <span className="min-w-0 flex-1 truncate">{node.name}</span>
                        {problems > 0 && (
                          <span
                            role="img"
                            aria-label={messages.lint.badge(problems)}
                            className="bg-destructive size-1.5 shrink-0 rounded-full"
                          />
                        )}
                      </button>
                    </li>
                  )
                })}
              </ul>
            </div>
          ))}
        </div>
      </SidebarSection>
    </section>
  )
}

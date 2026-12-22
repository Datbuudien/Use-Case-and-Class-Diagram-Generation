import { writeLayout } from '@uml/diagram-core'
import {
  Background,
  BackgroundVariant,
  ConnectionMode,
  ControlButton,
  Controls,
  MiniMap,
  ReactFlow,
  SelectionMode,
  useNodesInitialized,
  useReactFlow,
  useStoreApi,
  ViewportPortal,
  type Connection,
  type Edge,
  type FinalConnectionState,
  type OnSelectionChangeParams,
} from '@xyflow/react'
import { Map as MapIcon, SquareDashedMousePointer, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useMemo, useState, type DragEvent, type PointerEvent } from 'react'
import { toast } from 'sonner'
import { RemoteCursors, useAiHighlight, useCollab, usePeerSelection, usePublishPresence } from '@/features/collab'
import { messages } from '@/messages'
import { cn } from '@/shared/lib/utils'
import { runAction } from '../actions'
import { EdgeContextMenu, type EdgeMenuState } from '../edges/EdgeContextMenu'
import { UmlMarkerDefs } from '../edges/UmlMarkerDefs'
import { useEditorStore } from '../editor-store'
import { deleteSelection } from '../element-actions'
import { addPaletteNode, isPaletteKind, PALETTE_MIME } from '../palette/palette-items'
import { stageEdges, stageNodes } from '../reveal/reveal-plan'
import { RevealPrompt } from '../reveal/RevealPrompt'
import { useAiReveal } from '../reveal/use-ai-reveal'
import { useEditorShortcuts } from '../shortcuts/use-editor-shortcuts'
import { useAutoLayout } from '../use-auto-layout'
import {
  connectNodes,
  dropAnchors,
  nodeUnder,
  planConnection,
  type ConnectionPlan,
  type DropCandidate,
} from './connection'
import { decorateEdges, decorateNodes } from './decorate'
import { useDiagramContext } from './diagram-context'
import { EmptyDiagramHint } from './EmptyDiagramHint'
import { outlineOf } from './geometry'
import type { UmlFlowNode } from './flow-types'
import { edgeTypes, nodeTypes } from './registry'
import { useDiagramFlow } from './use-diagram-flow'

/**
 * Fits the view once, when a diagram that already has content is opened (the workspace remounts per diagram, so
 * opening a sample fits too). Adding elements by hand never moves the view. Deferred by a frame so the canvas
 * container and the system boundary (placed from measured use cases) have their final size.
 */
function FitOnOpen({ hasContent }: { hasContent: boolean }) {
  const initialized = useNodesInitialized()
  const { fitView } = useReactFlow()
  const [pending, setPending] = useState(hasContent)
  useEffect(() => {
    if (!pending || !initialized) return
    const frame = requestAnimationFrame(() => {
      void fitView({ padding: 0.1, maxZoom: 1 })
      setPending(false)
    })
    return () => cancelAnimationFrame(frame)
  }, [pending, initialized, fitView])
  return null
}

/** How long the camera takes to glide onto a diagram the AI has just written. */
const AI_FIT_MS = 650

/**
 * Brings what the AI has just written into view. A generation that replaces the open diagram (or fills an empty one)
 * would otherwise land wherever the old elements were, often off-screen; the camera glides there once per batch, after
 * the new nodes are measured, and never again while the same marks are shown.
 */
function FitOnAiBatch({ touched, staging }: { touched: ReadonlySet<string>; staging: boolean }) {
  const initialized = useNodesInitialized()
  const { fitView, getNodes } = useReactFlow()
  const [seen, setSeen] = useState<ReadonlySet<string>>(touched)
  const fresh = touched !== seen && touched.size > 0
  useEffect(() => {
    // A generation from this tab is being staged (reveal/): the pile sits in the middle of the view and the staging
    // fits the view itself once the elements have landed.
    if (staging && fresh) {
      const frame = requestAnimationFrame(() => setSeen(touched))
      return () => cancelAnimationFrame(frame)
    }
    // The batch record and the new elements may reach this tab in either order: until the elements are on the canvas
    // and measured there is nothing to fit (a batch about another diagram simply never gets here).
    if (!fresh || !initialized || !getNodes().some((node) => touched.has(node.id))) return
    const frame = requestAnimationFrame(() => {
      void fitView({ padding: 0.12, maxZoom: 1, duration: AI_FIT_MS })
      setSeen(touched)
    })
    return () => cancelAnimationFrame(frame)
  }, [fresh, staging, initialized, touched, fitView, getNodes])
  return null
}

/** Room for the panel to take its width before the view is measured against it. */
const PANEL_FIT_MS = 250

/**
 * The AI panel takes its width from the canvas, which would leave the right of the diagram behind it. When it opens
 * and something no longer fits, the view zooms out just enough — never in, and not at all when everything still fits.
 */
function FitBesideAiPanel() {
  const open = useEditorStore((state) => state.aiPanelOpen)
  const { fitView, getNodes, getNodesBounds, getViewport } = useReactFlow()
  const size = useStoreApi()
  const [wasOpen, setWasOpen] = useState(open)
  useEffect(() => {
    if (open === wasOpen) return
    const timer = setTimeout(() => {
      setWasOpen(open)
      const nodes = getNodes()
      if (!open || nodes.length === 0) return
      const { width, height } = size.getState()
      const { x, y, zoom } = getViewport()
      const bounds = getNodesBounds(nodes)
      const fits =
        bounds.x * zoom + x >= 0 &&
        bounds.y * zoom + y >= 0 &&
        (bounds.x + bounds.width) * zoom + x <= width &&
        (bounds.y + bounds.height) * zoom + y <= height
      if (!fits) void fitView({ padding: 0.1, maxZoom: zoom, duration: PANEL_FIT_MS })
    }, PANEL_FIT_MS)
    return () => clearTimeout(timer)
  }, [open, wasOpen, fitView, getNodes, getNodesBounds, getViewport, size])
  return null
}

const rejectionMessage = (plan: Extract<ConnectionPlan, { ok: false }>, tool: string) =>
  plan.reason === 'self'
    ? messages.connection.self
    : plan.reason === 'tool-not-allowed'
      ? messages.connection.toolNotAllowed(tool)
      : messages.connection.notAllowed

/** Where a mouse or touch gesture ended, in screen coordinates. */
const clientPoint = (event: MouseEvent | TouchEvent) => {
  const touch = 'changedTouches' in event ? event.changedTouches[0] : undefined
  const source = touch ?? (event as MouseEvent)
  return { x: source.clientX, y: source.clientY }
}

/** Nodes a relation can be dropped on, in drawing order; the boundary is not one of them. */
const dropCandidates = (nodes: readonly UmlFlowNode[]): DropCandidate[] =>
  nodes.flatMap((node) =>
    node.type === 'system' || !node.measured?.width || !node.measured.height
      ? []
      : [
          {
            key: node.id,
            box: { x: node.position.x, y: node.position.y, w: node.measured.width, h: node.measured.height },
            outline: outlineOf(node.type),
          },
        ],
  )

export function DiagramCanvas() {
  const { doc, diagramId, snapshot, canEdit } = useDiagramContext()
  const { undo, provider } = useCollab()
  const { screenToFlowPosition, getNodes } = useReactFlow<UmlFlowNode>()
  const flow = useDiagramFlow(snapshot, canEdit)
  const tool = useEditorStore((state) => state.tool)
  const selection = useEditorStore((state) => state.selection)
  const editingKey = useEditorStore((state) => state.editingKey)
  const setSelection = useEditorStore((state) => state.setSelection)
  const startEditing = useEditorStore((state) => state.startEditing)
  const stopEditing = useEditorStore((state) => state.stopEditing)
  const requestCondition = useEditorStore((state) => state.requestCondition)
  const setShortcutsOpen = useEditorStore((state) => state.setShortcutsOpen)
  const selectMode = useEditorStore((state) => state.selectMode)
  const setSelectMode = useEditorStore((state) => state.setSelectMode)
  const minimapOpen = useEditorStore((state) => state.minimapOpen)
  const setMinimapOpen = useEditorStore((state) => state.setMinimapOpen)
  const [menu, setMenu] = useState<EdgeMenuState | null>(null)

  const peerSelection = usePeerSelection(provider, diagramId)
  const aiTouched = useAiHighlight()
  const selectedKeys = useMemo(() => [...selection.nodes, ...selection.edges], [selection])
  const { publishCursor } = usePublishPresence(provider, diagramId, selectedKeys)
  const reveal = useAiReveal(diagramId, flow.nodes)
  const { quiet } = reveal
  const decoration = useMemo(
    () => ({
      peerSelection,
      aiTouched: quiet.size === 0 ? aiTouched : new Set([...aiTouched].filter((key) => !quiet.has(key))),
    }),
    [peerSelection, aiTouched, quiet],
  )
  const layout = useAutoLayout(diagramId)
  const nodes = useMemo(
    () => stageNodes(decorateNodes(flow.nodes, decoration), reveal.view),
    [flow.nodes, decoration, reveal.view],
  )
  const edges = useMemo(
    () => stageEdges(decorateEdges(flow.edges, decoration), reveal.view),
    [flow.edges, decoration, reveal.view],
  )

  const onPointerMove = useCallback(
    (event: PointerEvent) => publishCursor(screenToFlowPosition({ x: event.clientX, y: event.clientY })),
    [publishCursor, screenToFlowPosition],
  )

  const onSelectionChange = useCallback(
    ({ nodes, edges }: OnSelectionChangeParams) =>
      setSelection({ nodes: nodes.map((node) => node.id), edges: edges.map((edge) => edge.id) }),
    [setSelection],
  )

  const isValidConnection = useCallback(
    (connection: Connection | Edge) => planConnection(doc, diagramId, connection.source, connection.target, tool).ok,
    [doc, diagramId, tool],
  )

  // Every relation drawn by hand is created here rather than in onConnect, which only fires on a handle: a drop
  // anywhere on a node's body connects too, and the drop point decides where the relation is pinned.
  const onConnectEnd = useCallback(
    (event: MouseEvent | TouchEvent, state: FinalConnectionState) => {
      const source = state.fromNode?.id
      if (!canEdit || !source) return
      const point = screenToFlowPosition(clientPoint(event))
      const candidates = dropCandidates(getNodes())
      const target =
        nodeUnder(candidates, point, source) ?? candidates.find((candidate) => candidate.key === state.toNode?.id)
      // Released on nothing, or back on its own node: nothing was meant, as with a drop on the background.
      if (!target || target.key === source) return
      const anchors = dropAnchors(state.fromHandle?.position, target, point)
      const outcome = runAction(() => connectNodes(doc, diagramId, source, target.key, tool, anchors))
      if (outcome?.status === 'needs-condition') {
        requestCondition({ kind: 'connect', diagramId, source, target: target.key, anchors })
      }
      if (outcome?.status === 'rejected') toast.error(rejectionMessage(outcome.plan, tool))
    },
    [canEdit, doc, diagramId, tool, requestCondition, screenToFlowPosition, getNodes],
  )

  const saveDragged = useCallback(
    (dragged: UmlFlowNode[]) => {
      const layout = Object.fromEntries(dragged.map((node) => [node.id, { x: node.position.x, y: node.position.y }]))
      runAction(() => writeLayout(doc, diagramId, layout))
    },
    [doc, diagramId],
  )
  const onNodeDragStop = useCallback(
    (_event: unknown, _node: UmlFlowNode, dragged: UmlFlowNode[]) => saveDragged(dragged),
    [saveDragged],
  )
  // A box-selected group is moved by its selection rectangle, which reports its own drag rather than a node drag.
  const onSelectionDragStop = useCallback(
    (_event: unknown, dragged: UmlFlowNode[]) => saveDragged(dragged),
    [saveDragged],
  )

  const onDragOver = (event: DragEvent) => {
    if (!canEdit || !event.dataTransfer.types.includes(PALETTE_MIME)) return
    event.preventDefault()
    event.dataTransfer.dropEffect = 'copy'
  }

  const onDrop = (event: DragEvent) => {
    const kind = event.dataTransfer.getData(PALETTE_MIME)
    if (!canEdit || !isPaletteKind(kind)) return
    event.preventDefault()
    const center = screenToFlowPosition({ x: event.clientX, y: event.clientY })
    runAction(() => addPaletteNode(doc, diagramId, kind, center))
  }

  const systemKeys = new Set(snapshot.nodes.filter((node) => node.nodeType === 'system').map((node) => node.key))
  // The boundary is drawn around the use cases, not drawn by hand, so it is never deleted with them.
  const deletable = [...selection.nodes.filter((key) => !systemKeys.has(key)), ...selection.edges]
  const removeSelected = () => {
    if (canEdit && deletable.length > 0) deleteSelection(doc, diagramId, deletable)
  }
  useEditorShortcuts({
    delete: removeSelected,
    selectMode: () => setSelectMode(!selectMode),
    undo: () => undo.undo(),
    redo: () => undo.redo(),
    selectAll: flow.selectAll,
    help: () => setShortcutsOpen(true),
    escape: () => {
      if (menu) setMenu(null)
      else if (editingKey) stopEditing()
      else flow.clearSelection()
    },
  })

  return (
    <div
      className="relative min-h-0 min-w-0 flex-1 bg-[var(--uml-canvas-bg)]"
      data-testid="diagram-canvas"
      data-diagram-type={snapshot.type}
      onDragOver={onDragOver}
      onDrop={onDrop}
      onPointerMove={onPointerMove}
      onPointerLeave={() => publishCursor(null)}
    >
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        edgeTypes={edgeTypes}
        onNodesChange={flow.onNodesChange}
        onEdgesChange={flow.onEdgesChange}
        onSelectionChange={onSelectionChange}
        onConnectEnd={onConnectEnd}
        isValidConnection={isValidConnection}
        onNodeDragStop={onNodeDragStop}
        onSelectionDragStop={onSelectionDragStop}
        onNodeDoubleClick={(_event, node) => canEdit && startEditing(node.id)}
        onEdgeContextMenu={(event, edge) => {
          event.preventDefault()
          if (canEdit) setMenu({ edgeKey: edge.id, x: event.clientX, y: event.clientY })
        }}
        onPaneClick={() => setMenu(null)}
        connectionMode={ConnectionMode.Loose}
        connectionRadius={48}
        nodesDraggable={canEdit}
        nodesConnectable={canEdit}
        elementsSelectable
        selectionKeyCode="Shift"
        // Area selection: a drag on the background draws the box; the middle and right buttons (and Space) still pan.
        selectionOnDrag={selectMode}
        panOnDrag={selectMode ? [1, 2] : true}
        selectionMode={SelectionMode.Partial}
        multiSelectionKeyCode={['Control', 'Meta']}
        deleteKeyCode={null}
        zoomOnDoubleClick={false}
        minZoom={0.1}
        maxZoom={2}
        className={cn('uml-canvas', selectMode && 'uml-select-mode')}
        proOptions={{ hideAttribution: true }}
      >
        <ViewportPortal>
          <UmlMarkerDefs />
        </ViewportPortal>
        <RemoteCursors provider={provider} diagramId={diagramId} />
        <Background variant={BackgroundVariant.Lines} gap={32} color="var(--uml-grid)" />
        <Controls showInteractive={false} position="bottom-left">
          <ControlButton
            className={cn('uml-control-icon', selectMode && 'uml-control-active')}
            aria-label={messages.canvas.selectMode}
            aria-pressed={selectMode}
            title={selectMode ? messages.canvas.selectModeOn : messages.canvas.selectModeOff}
            data-testid="toggle-select-mode"
            onClick={() => setSelectMode(!selectMode)}
          >
            <SquareDashedMousePointer />
          </ControlButton>
          <ControlButton
            className={cn('uml-control-icon', minimapOpen && 'uml-control-active')}
            aria-label={messages.canvas.minimap}
            aria-pressed={minimapOpen}
            title={minimapOpen ? messages.canvas.minimapHide : messages.canvas.minimapShow}
            data-testid="toggle-minimap"
            onClick={() => setMinimapOpen(!minimapOpen)}
          >
            <MapIcon />
          </ControlButton>
          {canEdit && deletable.length > 0 && (
            <ControlButton
              className="uml-control-icon uml-control-danger"
              aria-label={messages.canvas.deleteSelected(deletable.length)}
              title={messages.canvas.deleteSelected(deletable.length)}
              data-testid="delete-selected"
              onClick={removeSelected}
            >
              <Trash2 />
            </ControlButton>
          )}
        </Controls>
        {minimapOpen && (
          <MiniMap
            pannable
            zoomable
            nodeBorderRadius={6}
            nodeColor={(node) => (aiTouched.has(node.id) ? 'var(--uml-ai-highlight)' : 'var(--uml-node-border)')}
          />
        )}
        <FitOnOpen hasContent={!flow.isEmpty} />
        <FitOnAiBatch touched={aiTouched} staging={reveal.view !== null} />
        <FitBesideAiPanel />
      </ReactFlow>
      <EdgeContextMenu state={menu} onClose={() => setMenu(null)} />
      <RevealPrompt
        view={reveal.view}
        arranging={layout.busy}
        onArrange={() => void layout.run()}
        onKeep={reveal.keepAiLayout}
      />
      {flow.isEmpty && reveal.view === null && <EmptyDiagramHint type={snapshot.type} canEdit={canEdit} />}
    </div>
  )
}

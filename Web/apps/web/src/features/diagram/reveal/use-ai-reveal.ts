import { useReactFlow, useStore, type ReactFlowState } from '@xyflow/react'
import { useEffect, useMemo, useState } from 'react'
import { useAiBatches, useAiHighlight, useCollab } from '@/features/collab'
import { motionMs } from '@/shared/lib/motion'
import type { UmlFlowNode } from '../canvas/flow-types'
import { arrangeMs, dropStepMs, SETTLE_MS, WAIT_LIMIT_MS, type RevealPhase, type RevealView } from './reveal-plan'
import { useRevealStore } from './reveal-store'

const NOTHING: ReadonlySet<string> = new Set()

type Run = { jobId: string; phase: RevealPhase; shown: number; center: { x: number; y: number } }

/** Middle of the visible pane in flow coordinates, as a string so the selector result compares by value. */
const paneCenter = (state: ReactFlowState): string => {
  const [x, y, zoom] = state.transform
  return `${(state.width / 2 - x) / zoom},${(state.height / 2 - y) / zoom}`
}

const parseCenter = (value: string) => {
  const [x = 0, y = 0] = value.split(',').map(Number)
  return { x, y }
}

/**
 * Stages the diagram a generation from this tab just wrote (see reveal-plan.ts). It starts when the AI panel reports
 * a finished generation for this diagram and the batch of that job has reached the document; it only stages a
 * diagram made entirely by that batch, so an edit never piles up a diagram somebody laid out by hand.
 */
export function useAiReveal(diagramId: string, nodes: readonly UmlFlowNode[]) {
  const { doc } = useCollab()
  const { fitView } = useReactFlow()
  const request = useRevealStore((state) => state.reveals[diagramId])
  const finish = useRevealStore((state) => state.finish)
  const arrange = useRevealStore((state) => state.arrange)
  const batches = useAiBatches(doc)
  const center = useStore(paneCenter)
  const [run, setRun] = useState<Run | null>(null)
  const aiTouched = useAiHighlight()
  // Elements this staging has shown: the usual "the AI just wrote this" marks would replay their own entrance on them
  // once the staging is over, so they stay quiet until those marks expire.
  const [quiet, setQuiet] = useState<ReadonlySet<string>>(NOTHING)

  const batch = request ? batches.find((candidate) => candidate.jobId === request.jobId) : undefined
  const written = batch ? new Set(batch.keys) : null
  const elements = nodes.filter((node) => node.type !== 'system')
  const fresh = written !== null && elements.length > 0 && elements.every((node) => written.has(node.id))
  const order = written === null ? [] : elements.filter((node) => written.has(node.id)).map((node) => node.id)
  const count = order.length

  // Steps that follow from what is known right now are taken while rendering, so no frame shows the old state.
  if (!request) {
    if (run !== null) setRun(null)
  } else if (run === null || run.jobId !== request.jobId) {
    setRun({ jobId: request.jobId, phase: 'waiting', shown: 0, center: parseCenter(center) })
  } else if (run.phase === 'waiting' && fresh) {
    setRun({ ...run, phase: request.arrange ? 'arranging' : 'dropping', shown: request.arrange ? count : 0 })
    setQuiet(written)
  } else if (request.arrange && (run.phase === 'dropping' || run.phase === 'stacked')) {
    setRun({ ...run, phase: 'arranging', shown: count })
  }

  if (run === null && quiet.size > 0 && ![...quiet].some((key) => aiTouched.has(key))) setQuiet(NOTHING)

  const phase = run?.phase ?? null
  const shown = run?.shown ?? 0
  const notStageable = phase === 'waiting' && batch !== undefined && !fresh

  useEffect(() => {
    if (notStageable) finish(diagramId)
  }, [notStageable, finish, diagramId])

  useEffect(() => {
    if (phase !== 'waiting') return
    const timer = setTimeout(() => finish(diagramId), WAIT_LIMIT_MS)
    return () => clearTimeout(timer)
  }, [phase, finish, diagramId])

  useEffect(() => {
    if (phase !== 'dropping') return
    const timer = setTimeout(
      () =>
        setRun((current) =>
          current === null || current.phase !== 'dropping'
            ? current
            : current.shown + 1 >= count
              ? { ...current, shown: count, phase: 'stacked' }
              : { ...current, shown: current.shown + 1 },
        ),
      dropStepMs(count),
    )
    return () => clearTimeout(timer)
  }, [phase, shown, count])

  useEffect(() => {
    if (phase !== 'arranging') return
    const timer = setTimeout(() => {
      setRun((current) => (current === null ? current : { ...current, phase: 'settling' }))
      void fitView({ padding: 0.12, maxZoom: 1, duration: motionMs(600) })
    }, arrangeMs(count))
    return () => clearTimeout(timer)
  }, [phase, count, fitView])

  useEffect(() => {
    if (phase !== 'settling') return
    const timer = setTimeout(() => finish(diagramId), SETTLE_MS)
    return () => clearTimeout(timer)
  }, [phase, finish, diagramId])

  // Kept stable between renders: the canvas restages every element whenever the view changes.
  const orderKey = order.join('|')
  const view = useMemo<RevealView | null>(
    () =>
      run === null || notStageable
        ? null
        : { phase: run.phase, order: orderKey === '' ? [] : orderKey.split('|'), shown: run.shown, center: run.center },
    [run, notStageable, orderKey],
  )

  return {
    view,
    /** Keys whose AI marks are held back (see `quiet`). */
    quiet,
    /** Spreads the pile out to the layout the AI came with, without laying the diagram out again. */
    keepAiLayout: () => arrange(diagramId),
  }
}

import { cn } from 'cn'
import { messages } from '@/messages'
import { formatDateTime } from '@/shared/lib/format-date'
import { snapshotAuthor, snapshotName } from './snapshot-name'
import type { SnapshotTree as Tree, TreeRow } from './snapshot-tree'

const ROW = 56
const MID = ROW / 2
const LANE = 14
const laneX = (lane: number) => LANE / 2 + lane * LANE

/** One colour per column, so two branches running side by side can be told apart. */
const LANE_COLOURS = ['text-sky-500', 'text-violet-500', 'text-emerald-500', 'text-amber-500', 'text-rose-500']
const colourOf = (lane: number) => LANE_COLOURS[lane % LANE_COLOURS.length]!

/** A line between two points of a row: straight in one column, a soft S-bend when it changes column. */
const segment = (x1: number, y1: number, x2: number, y2: number) =>
  x1 === x2
    ? `M ${x1} ${y1} L ${x2} ${y2}`
    : `M ${x1} ${y1} C ${x1} ${(y1 + y2) / 2} ${x2} ${(y1 + y2) / 2} ${x2} ${y2}`

/** The graph part of a row: the lines that cross it, the line into its parent and its own dot. */
function RowGraph({ row, width }: { row: TreeRow; width: number }) {
  const lines: { d: string; lane: number }[] = []
  row.above.forEach((id, column) => {
    if (id === null) return
    lines.push({
      d:
        id === row.snapshot.id
          ? segment(laneX(column), 0, laneX(row.lane), MID)
          : segment(laneX(column), 0, laneX(column), MID),
      lane: id === row.snapshot.id ? row.lane : column,
    })
  })
  row.below.forEach((id, column) => {
    if (id === null) return
    lines.push({
      d:
        column === row.lane
          ? segment(laneX(row.lane), MID, laneX(column), ROW)
          : segment(laneX(column), MID, laneX(column), ROW),
      lane: column,
    })
  })
  const x = laneX(row.lane)

  return (
    <svg width={Math.max(width, 1) * LANE} height={ROW} className="shrink-0" aria-hidden>
      {lines.map((line, index) => (
        <path
          key={index}
          d={line.d}
          className={colourOf(line.lane)}
          stroke="currentColor"
          strokeWidth={2}
          fill="none"
        />
      ))}
      {row.snapshot.head && (
        <circle
          cx={x}
          cy={MID}
          r={7.5}
          className={colourOf(row.lane)}
          fill="none"
          stroke="currentColor"
          strokeWidth={2}
        />
      )}
      <circle
        cx={x}
        cy={MID}
        r={4.5}
        className={cn(colourOf(row.lane), row.snapshot.reason === 'manual' ? 'fill-current' : 'fill-background')}
        stroke="currentColor"
        strokeWidth={2}
      />
    </svg>
  )
}

type SnapshotTreeProps = {
  tree: Tree
  selectedId: string | null
  myId: string | undefined
  /** Members' emails by account id, to name who took each snapshot. */
  emails?: ReadonlyMap<string, string>
  onSelect: (snapshotId: string) => void
}

/**
 * The snapshots of a project as a vertical graph, newest on top. A filled dot is a snapshot somebody asked for, a
 * hollow one a snapshot taken automatically; the ringed dot is where the document stands now. Each row is a button:
 * picking one shows its content beside the tree.
 */
export function SnapshotTree({ tree, selectedId, myId, emails, onSelect }: SnapshotTreeProps) {
  return (
    <ol aria-label={messages.snapshots.tree} className="flex flex-col" data-testid="snapshot-tree">
      {tree.rows.map((row) => {
        const { snapshot } = row
        const selected = snapshot.id === selectedId
        return (
          <li key={snapshot.id}>
            <button
              type="button"
              className={cn(
                'hover:bg-muted/60 focus-visible:ring-ring/50 flex w-full items-center gap-2 rounded-md pr-2 text-left outline-none focus-visible:ring-3',
                selected && 'bg-muted',
              )}
              style={{ height: ROW }}
              aria-pressed={selected}
              aria-current={snapshot.head ? 'step' : undefined}
              data-testid="snapshot-node"
              data-snapshot-id={snapshot.id}
              data-parent-id={row.parentId ?? ''}
              data-lane={row.lane}
              data-head={snapshot.head}
              onClick={() => onSelect(snapshot.id)}
            >
              <RowGraph row={row} width={tree.width} />
              <span className="min-w-0 flex-1">
                <span className="flex items-center gap-1.5">
                  <span className="truncate text-sm font-medium" data-testid="snapshot-node-name">
                    {snapshotName(snapshot)}
                  </span>
                  {snapshot.head && (
                    <span className="bg-primary text-primary-foreground shrink-0 rounded px-1.5 py-px text-[10px] font-medium">
                      {messages.snapshots.current}
                    </span>
                  )}
                </span>
                <span className="text-muted-foreground block truncate text-xs">
                  {formatDateTime(snapshot.createdAt)} · {messages.snapshots.reasons[snapshot.reason]} ·{' '}
                  {snapshotAuthor(snapshot, myId, emails)}
                </span>
              </span>
            </button>
          </li>
        )
      })}
    </ol>
  )
}

import { Bar, BarChart, CartesianGrid, Legend, Tooltip, XAxis, YAxis } from 'recharts'
import { messages } from '@/messages'
import { formatInteger, formatSeconds, formatSecondsTick } from '@/shared/lib/format-number'
import type { ModelLatency } from './chart-data'
import { chartClass, tableClass } from './helpers'
import { TableView } from './parts'

const text = messages.stats.admin

const axisTick = { fill: 'var(--muted-foreground)', fontSize: 11 }
const tooltipStyle = {
  background: 'var(--popover)',
  border: '1px solid var(--border)',
  borderRadius: 8,
  color: 'var(--popover-foreground)',
  fontSize: 12,
}

/**
 * p50 and p95 side by side for each model that answered — the fine-tuned local model against the fallback is the
 * comparison the operations table of the report needs. One axis, in seconds.
 */
export function LatencyChart({ rows }: { rows: ModelLatency[] }) {
  if (rows.length === 0) return <p className="text-muted-foreground text-sm">{text.latencyEmpty}</p>
  return (
    <div className={chartClass} data-testid="latency-chart">
      <BarChart
        responsive
        accessibilityLayer
        data={rows}
        barGap={2}
        style={{ width: '100%', height: 240 }}
        margin={{ top: 8, right: 8, bottom: 0, left: 0 }}
      >
        <CartesianGrid vertical={false} stroke="var(--border)" />
        <XAxis dataKey="label" tickLine={false} axisLine={false} tick={axisTick} />
        <YAxis tickLine={false} axisLine={false} tick={axisTick} width={44} tickFormatter={formatSecondsTick} />
        <Tooltip
          cursor={{ fill: 'var(--muted)' }}
          itemSorter="dataKey"
          contentStyle={tooltipStyle}
          formatter={(value) => text.seconds(formatSeconds(Number(value)))}
          labelFormatter={(_, payload) => String(payload[0]?.payload?.model ?? '')}
        />
        <Legend iconType="circle" iconSize={8} itemSorter={null} wrapperStyle={{ fontSize: 12 }} />
        <Bar dataKey="p50" name={text.p50} fill="var(--viz-series-1)" radius={[4, 4, 0, 0]} maxBarSize={32} />
        <Bar dataKey="p95" name={text.p95} fill="var(--viz-series-2)" radius={[4, 4, 0, 0]} maxBarSize={32} />
      </BarChart>
      <TableView>
        <table className={tableClass} data-testid="latency-table">
          <thead>
            <tr>
              <th>{text.model}</th>
              <th className="text-right">{text.p50}</th>
              <th className="text-right">{text.p95}</th>
              <th className="text-right">{text.samples}</th>
              <th className="text-right">{text.calls}</th>
            </tr>
          </thead>
          <tbody className="tabular-nums">
            {rows.map((row) => (
              <tr key={row.model}>
                <td className="break-all">{row.model}</td>
                <td className="text-right">{formatSeconds(row.p50)}</td>
                <td className="text-right">{formatSeconds(row.p95)}</td>
                <td className="text-right">{formatInteger(row.samples)}</td>
                <td className="text-right">{formatInteger(row.calls)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableView>
    </div>
  )
}

import { Bar, BarChart, CartesianGrid, Legend, Tooltip, XAxis, YAxis } from 'recharts'
import { messages } from '@/messages/vi'
import { formatCompact, formatInteger } from '@/shared/lib/format-number'
import type { TokenDay } from './chart-data'
import { tableClass } from './helpers'
import { TableView } from './parts'

const text = messages.stats

const axisTick = { fill: 'var(--muted-foreground)', fontSize: 11 }
const tooltipStyle = {
  background: 'var(--popover)',
  border: '1px solid var(--border)',
  borderRadius: 8,
  color: 'var(--popover-foreground)',
  fontSize: 12,
}

/** Tokens per day, input and output stacked: the height of a bar is what the day cost against the quota. */
export function TokensChart({ days }: { days: TokenDay[] }) {
  const empty = days.every((day) => day.total === 0)
  return (
    <div className="flex flex-col gap-2" data-testid="tokens-chart">
      {empty ? (
        <p className="text-muted-foreground text-sm">{messages.stats.usage.perDayEmpty}</p>
      ) : (
        <BarChart
          responsive
          accessibilityLayer
          data={days}
          style={{ width: '100%', height: 260 }}
          margin={{ top: 8, right: 8, bottom: 0, left: 0 }}
        >
          <CartesianGrid vertical={false} stroke="var(--border)" />
          <XAxis dataKey="label" tickLine={false} axisLine={false} tick={axisTick} minTickGap={12} />
          <YAxis tickLine={false} axisLine={false} tick={axisTick} width={44} tickFormatter={formatCompact} />
          <Tooltip
            cursor={{ fill: 'var(--muted)' }}
            itemSorter="dataKey"
            contentStyle={tooltipStyle}
            formatter={(value) => formatInteger(Number(value))}
          />
          <Legend iconType="circle" iconSize={8} itemSorter={null} wrapperStyle={{ fontSize: 12 }} />
          {/* A 1px surface stroke on each segment leaves a 2px gap between input and output. */}
          <Bar
            dataKey="tokensIn"
            name={text.tokensIn}
            stackId="tokens"
            fill="var(--viz-series-1)"
            stroke="var(--background)"
            strokeWidth={1}
            maxBarSize={28}
          />
          <Bar
            dataKey="tokensOut"
            name={text.tokensOut}
            stackId="tokens"
            fill="var(--viz-series-2)"
            stroke="var(--background)"
            strokeWidth={1}
            radius={[4, 4, 0, 0]}
            maxBarSize={28}
          />
        </BarChart>
      )}
      <TableView>
        <table className={tableClass} data-testid="tokens-table">
          <thead>
            <tr>
              <th>{text.day}</th>
              <th className="text-right">{text.tokensIn}</th>
              <th className="text-right">{text.tokensOut}</th>
              <th className="text-right">{text.requests}</th>
              <th className="text-right">{text.errors}</th>
            </tr>
          </thead>
          <tbody className="tabular-nums">
            {days.map((day) => (
              <tr key={day.day}>
                <td>{day.label}</td>
                <td className="text-right">{formatInteger(day.tokensIn)}</td>
                <td className="text-right">{formatInteger(day.tokensOut)}</td>
                <td className="text-right">{formatInteger(day.requests)}</td>
                <td className="text-right">{formatInteger(day.errors)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableView>
    </div>
  )
}

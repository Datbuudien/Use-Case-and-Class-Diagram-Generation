import { useRef, useState } from 'react'
import { messages } from '@/messages/vi'
import { errorMessage } from '@/shared/api/error-message'
import { formatInteger, formatPercent, formatSeconds, NO_VALUE } from '@/shared/lib/format-number'
import { kpis, lastDays, latencyByModel, topUserRows, type Kpis } from './chart-data'
import type { RangeDays } from './helpers'
import { LatencyChart } from './LatencyChart'
import { LoadFailed, Panel, RangePicker, StatTile } from './parts'
import { QuotaEditor } from './QuotaEditor'
import { useOverview, useQuotaLimits } from './queries'
import { TopUsersTable } from './TopUsersTable'

const text = messages.stats.admin

const seconds = (ms: number | null) => (ms === null ? NO_VALUE : text.seconds(formatSeconds(ms)))

/** The platform-wide figures (F8, and the operations table of the report): KPIs, latency per model, top users. */
export function AdminDashboard({ currentUserId }: { currentUserId: string }) {
  const [days, setDays] = useState<RangeDays>(30)
  const overview = useOverview(lastDays(days))
  const limits = useQuotaLimits()
  // Each pick remounts the editor with the account filled in, whatever was typed there before.
  const [pick, setPick] = useState({ userId: '', count: 0 })
  const editor = useRef<HTMLDivElement>(null)

  const edit = (userId: string) => {
    setPick({ userId, count: pick.count + 1 })
    editor.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-muted-foreground text-xs">{text.description}</p>
        <RangePicker value={days} onChange={setDays} />
      </div>

      {overview.isError ? (
        <LoadFailed message={errorMessage(overview.error)} onRetry={() => void overview.refetch()} />
      ) : !overview.data ? (
        <p className="text-muted-foreground text-sm">{messages.app.loading}</p>
      ) : (
        <>
          <KpiTiles values={kpis(overview.data)} />
          <Panel title={text.latency} testId="admin-latency">
            <LatencyChart rows={latencyByModel(overview.data)} />
          </Panel>
          <Panel title={text.topUsers} testId="admin-top-users">
            <TopUsersTable rows={topUserRows(overview.data, limits.data)} currentUserId={currentUserId} onEdit={edit} />
          </Panel>
        </>
      )}

      <div ref={editor} className="scroll-mt-4">
        <Panel
          title={messages.stats.editor.title}
          description={messages.stats.editor.description}
          testId="admin-quotas"
        >
          <QuotaEditor key={pick.count} initialUserId={pick.userId} onSelect={edit} />
        </Panel>
      </div>
    </div>
  )
}

function KpiTiles({ values }: { values: Kpis }) {
  return (
    <section aria-label={text.kpis} className="grid grid-cols-2 gap-2 md:grid-cols-4" data-testid="admin-kpis">
      <StatTile label={text.totalTokens} value={formatInteger(values.totalTokens)} testId="kpi-tokens" />
      <StatTile label={text.requests} value={formatInteger(values.requests)} testId="kpi-requests" />
      <StatTile label={text.activeUsers} value={formatInteger(values.activeUsers)} testId="kpi-users" />
      <StatTile
        label={text.jobFailureRate}
        value={formatPercent(values.jobFailureRate)}
        hint={text.jobsOf(formatInteger(values.jobsFinished))}
        testId="kpi-job-failures"
      />
      <StatTile label={text.p50} value={seconds(values.latencyP50Ms)} testId="kpi-p50" />
      <StatTile label={text.p95} value={seconds(values.latencyP95Ms)} testId="kpi-p95" />
      <StatTile label={text.errorRate} value={formatPercent(values.errorRate)} testId="kpi-error-rate" />
      <StatTile label={text.repairRate} value={formatPercent(values.repairRate)} testId="kpi-repair-rate" />
      <StatTile label={text.fallbackRate} value={formatPercent(values.fallbackRate)} testId="kpi-fallback-rate" />
      <StatTile label={text.cacheHitRate} value={formatPercent(values.cacheHitRate)} testId="kpi-cache-rate" />
    </section>
  )
}

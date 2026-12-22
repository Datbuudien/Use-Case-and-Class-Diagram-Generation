import { useRef, useState } from 'react'
import { messages } from '@/messages'
import { errorMessage } from '@/shared/api/error-message'
import { formatInteger, formatPercent, formatSeconds, NO_VALUE } from '@/shared/lib/format-number'
import { prefersReducedMotion } from '@/shared/lib/motion'
import { kpis, lastDays, latencyByModel, type Kpis } from './chart-data'
import type { RangeDays } from './helpers'
import { LatencyChart } from './LatencyChart'
import { LoadFailed, LoadingBlock, Panel, RangePicker, StatTile } from './parts'
import { QuotaEditor } from './QuotaEditor'
import { useOverview } from './queries'
import { UsersTable } from './UsersTable'

const text = messages.stats.admin

const seconds = (ms: number | null) => (ms === null ? NO_VALUE : text.seconds(formatSeconds(ms)))

/** The platform-wide figures (F8, and the operations table of the report): KPIs, latency per model, top users. */
export function AdminDashboard({ currentUserId }: { currentUserId: string }) {
  const [days, setDays] = useState<RangeDays>(30)
  const range = lastDays(days)
  const overview = useOverview(range)
  // Each pick remounts the editor with the email filled in, whatever was typed there before.
  const [pick, setPick] = useState({ email: '', count: 0 })
  const editor = useRef<HTMLDivElement>(null)

  const edit = (email: string) => {
    setPick({ email, count: pick.count + 1 })
    editor.current?.scrollIntoView({ behavior: prefersReducedMotion() ? 'auto' : 'smooth', block: 'start' })
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex justify-end">
        <RangePicker value={days} onChange={setDays} />
      </div>

      {overview.isError ? (
        <LoadFailed message={errorMessage(overview.error)} onRetry={() => void overview.refetch()} />
      ) : !overview.data ? (
        <LoadingBlock className="h-44" />
      ) : (
        <>
          <KpiTiles values={kpis(overview.data)} />
          <Panel title={text.latency} testId="admin-latency">
            <LatencyChart rows={latencyByModel(overview.data)} />
          </Panel>
        </>
      )}

      <Panel title={text.users} description={text.usersDescription} testId="admin-users-panel">
        <UsersTable range={range} currentUserId={currentUserId} onEdit={edit} />
      </Panel>

      <div ref={editor} className="scroll-mt-4">
        <Panel
          title={messages.stats.editor.title}
          description={messages.stats.editor.description}
          testId="admin-quotas"
        >
          <QuotaEditor key={pick.count} initialEmail={pick.email} onSelect={edit} />
        </Panel>
      </div>
    </div>
  )
}

function KpiTiles({ values }: { values: Kpis }) {
  return (
    <section
      aria-label={text.kpis}
      // One table of figures rather than ten boxes: the rules between them are the gaps showing the border colour.
      className="bg-border [&>*]:bg-card grid grid-cols-2 gap-px overflow-hidden rounded-lg border lg:grid-cols-5 [&>*]:p-4"
      data-testid="admin-kpis"
    >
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

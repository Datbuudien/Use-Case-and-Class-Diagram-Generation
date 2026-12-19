import { useState } from 'react'
import { messages } from '@/messages'
import { errorMessage } from '@/shared/api/error-message'
import { formatInteger } from '@/shared/lib/format-number'
import { lastDays, quotaGauge, tokensPerDay } from './chart-data'
import type { RangeDays } from './helpers'
import { LoadFailed, Panel, RangePicker, StatTile } from './parts'
import { QuotaMeter } from './QuotaMeter'
import { useMyQuota, useMyUsage } from './queries'
import { TokensChart } from './TokensChart'

const text = messages.stats

/** The signed-in user's own AI usage: today's quota, totals and tokens per day over a range (F8). */
export function UsageDashboard({ email }: { email: string }) {
  const [days, setDays] = useState<RangeDays>(30)
  const usage = useMyUsage(lastDays(days))
  const quota = useMyQuota()

  return (
    <div className="flex flex-col gap-4">
      <Panel title={text.quota.title} testId="usage-quota">
        {quota.data ? (
          <QuotaMeter gauge={quotaGauge(quota.data)} />
        ) : quota.isError ? (
          <LoadFailed message={errorMessage(quota.error)} onRetry={() => void quota.refetch()} />
        ) : (
          <p className="text-muted-foreground text-sm">{messages.app.loading}</p>
        )}
        {email && <Account email={email} />}
      </Panel>

      <Panel
        title={text.usage.perDay}
        description={text.usage.description}
        actions={<RangePicker value={days} onChange={setDays} />}
        testId="usage-tokens"
      >
        {usage.data ? (
          <>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
              <StatTile
                label={text.usage.totalTokens}
                value={formatInteger(usage.data.totals.tokensIn + usage.data.totals.tokensOut)}
                hint={`${text.tokensIn} ${formatInteger(usage.data.totals.tokensIn)} · ${text.tokensOut} ${formatInteger(usage.data.totals.tokensOut)}`}
                testId="usage-total-tokens"
              />
              <StatTile
                label={text.usage.requests}
                value={formatInteger(usage.data.totals.requests)}
                testId="usage-requests"
              />
              <StatTile
                label={text.usage.errors}
                value={formatInteger(usage.data.totals.errors)}
                testId="usage-errors"
              />
            </div>
            <TokensChart days={tokensPerDay(usage.data)} />
          </>
        ) : usage.isError ? (
          <LoadFailed message={text.loadFailed} onRetry={() => void usage.refetch()} />
        ) : (
          <p className="text-muted-foreground text-sm">{messages.app.loading}</p>
        )}
      </Panel>
    </div>
  )
}

/** The account the figures belong to, by the email an administrator changes its quota with. */
function Account({ email }: { email: string }) {
  return (
    <div className="flex flex-col gap-1 border-t pt-3 text-xs">
      <p>
        <span className="text-muted-foreground">{text.usage.account}:</span>{' '}
        <span className="font-medium break-all" data-testid="account-email">
          {email}
        </span>
      </p>
      <p className="text-muted-foreground">{text.usage.accountHint}</p>
    </div>
  )
}

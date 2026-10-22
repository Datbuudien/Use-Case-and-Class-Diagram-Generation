import { Copy } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { messages } from '@/messages/vi'
import { errorMessage } from '@/shared/api/error-message'
import { copyText } from '@/shared/lib/clipboard'
import { formatInteger } from '@/shared/lib/format-number'
import { Button } from '@/shared/ui/button'
import { lastDays, quotaGauge, tokensPerDay } from './chart-data'
import type { RangeDays } from './helpers'
import { LoadFailed, Panel, RangePicker, StatTile } from './parts'
import { QuotaMeter } from './QuotaMeter'
import { useMyQuota, useMyUsage } from './queries'
import { TokensChart } from './TokensChart'

const text = messages.stats

/** The signed-in user's own AI usage: today's quota, totals and tokens per day over a range (F8). */
export function UsageDashboard({ userId }: { userId: string }) {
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
        <AccountId userId={userId} />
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

/** The account id, for asking an administrator to change the limit: stats knows accounts by id only. */
function AccountId({ userId }: { userId: string }) {
  return (
    <div className="flex flex-col gap-1 border-t pt-3 text-xs">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-muted-foreground">{text.usage.accountId}:</span>
        <code className="font-mono select-all" data-testid="account-id">
          {userId}
        </code>
        <Button
          variant="ghost"
          size="icon-xs"
          aria-label={text.usage.copy}
          onClick={async () => {
            if (await copyText(userId)) toast.success(text.usage.copied)
            else toast.error(text.usage.copyFailed)
          }}
        >
          <Copy />
        </Button>
      </div>
      <p className="text-muted-foreground">{text.usage.accountIdHint}</p>
    </div>
  )
}

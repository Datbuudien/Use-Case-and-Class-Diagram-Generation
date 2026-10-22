import { Pencil } from 'lucide-react'
import { shortAccount } from '@/features/projects'
import { messages } from '@/messages/vi'
import { formatInteger, NO_VALUE } from '@/shared/lib/format-number'
import { Button } from '@/shared/ui/button'
import type { TopUserRow } from './chart-data'
import { tableClass } from './helpers'

const text = messages.stats.admin

type TopUsersTableProps = {
  rows: TopUserRow[]
  currentUserId: string
  onEdit: (userId: string) => void
}

export function TopUsersTable({ rows, currentUserId, onEdit }: TopUsersTableProps) {
  if (rows.length === 0) return <p className="text-muted-foreground text-sm">{text.topUsersEmpty}</p>
  return (
    <div className="overflow-x-auto">
      <table className={tableClass} data-testid="top-users">
        <thead>
          <tr>
            <th>{text.user}</th>
            <th className="text-right">{messages.stats.tokens}</th>
            <th className="text-right">{text.calls}</th>
            <th className="text-right">{messages.stats.errors}</th>
            <th className="text-right">{text.limit}</th>
            <th>
              <span className="sr-only">{text.editLimit}</span>
            </th>
          </tr>
        </thead>
        <tbody className="tabular-nums">
          {rows.map((row) => (
            <tr key={row.userId} data-testid="top-user" data-user-id={row.userId}>
              <td>
                <span className="font-mono" title={row.userId}>
                  {shortAccount(row.userId)}
                </span>
                {row.userId === currentUserId && <span className="text-muted-foreground ml-1">{text.you}</span>}
              </td>
              <td className="text-right">{formatInteger(row.totalTokens)}</td>
              <td className="text-right">{formatInteger(row.requests)}</td>
              <td className="text-right">{formatInteger(row.errors)}</td>
              <td className="text-right" data-testid="top-user-limit">
                {row.limit === null ? NO_VALUE : formatInteger(row.limit)}
                {row.overridden && <span className="text-muted-foreground ml-1">({text.ownLimit})</span>}
              </td>
              <td className="text-right">
                <Button
                  variant="ghost"
                  size="icon-xs"
                  aria-label={text.editLimitOf(shortAccount(row.userId))}
                  data-testid="top-user-edit"
                  onClick={() => onEdit(row.userId)}
                >
                  <Pencil />
                </Button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

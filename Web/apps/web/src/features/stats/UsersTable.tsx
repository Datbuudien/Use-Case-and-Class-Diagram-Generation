import { ChevronLeft, ChevronRight, Pencil, Search } from 'lucide-react'
import { useEffect, useState } from 'react'
import { shortAccount } from '@/features/projects'
import { messages } from '@/messages'
import { errorMessage } from '@/shared/api/error-message'
import { formatInteger } from '@/shared/lib/format-number'
import { Button } from '@/shared/ui/button'
import { Input } from '@/shared/ui/input'
import type { DayRange } from './api'
import { tableClass } from './helpers'
import { LoadFailed } from './parts'
import { useAdminUsers } from './queries'

const text = messages.stats.admin

/** Typing pauses this long before the list is asked again. */
const SEARCH_DELAY_MS = 300

type UsersTableProps = {
  range: DayRange
  currentUserId: string
  /** Fills the quota editor with the email of a row; rows the auth service could not name have no pencil. */
  onEdit: (email: string) => void
}

/** Every account of the platform, most tokens in the range first, then by email; searchable by email, by pages. */
export function UsersTable({ range, currentUserId, onEdit }: UsersTableProps) {
  const [typed, setTyped] = useState('')
  const [query, setQuery] = useState('')
  const [page, setPage] = useState(0)
  const users = useAdminUsers(range, query, page)

  useEffect(() => {
    const timer = setTimeout(() => {
      setQuery(typed.trim())
      setPage(0)
    }, SEARCH_DELAY_MS)
    return () => clearTimeout(timer)
  }, [typed])

  const data = users.data
  const pages = data ? Math.max(1, Math.ceil(data.total / data.size)) : 1

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="relative w-full max-w-xs">
          <Search className="text-muted-foreground pointer-events-none absolute top-1/2 left-2 size-3.5 -translate-y-1/2" />
          <Input
            type="search"
            value={typed}
            placeholder={text.search}
            aria-label={text.search}
            className="h-8 pl-7 text-xs"
            data-testid="admin-users-search"
            onChange={(event) => setTyped(event.target.value)}
          />
        </div>
        {data && (
          <p className="text-muted-foreground text-xs" data-testid="admin-users-total">
            {text.usersCount(formatInteger(data.total))}
          </p>
        )}
      </div>
      {data && !data.named && <p className="text-muted-foreground text-xs">{text.usersUnnamed}</p>}

      {users.isError && !data ? (
        <LoadFailed message={errorMessage(users.error)} onRetry={() => void users.refetch()} />
      ) : !data ? (
        <p className="text-muted-foreground text-sm">{messages.app.loading}</p>
      ) : data.users.length === 0 ? (
        <p className="text-muted-foreground text-sm">{query ? text.usersNoMatch : text.usersEmpty}</p>
      ) : (
        <div className="overflow-x-auto">
          <table className={tableClass} data-testid="admin-users">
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
              {data.users.map((row) => (
                <tr key={row.userId} data-testid="admin-user" data-user-id={row.userId}>
                  <td>
                    {row.email ? (
                      <span className="break-all">{row.email}</span>
                    ) : (
                      <span className="font-mono">{shortAccount(row.userId)}</span>
                    )}
                    {row.userId === currentUserId && <span className="text-muted-foreground ml-1">{text.you}</span>}
                  </td>
                  <td className="text-right">{formatInteger(row.tokensIn + row.tokensOut)}</td>
                  <td className="text-right">{formatInteger(row.requests)}</td>
                  <td className="text-right">{formatInteger(row.errors)}</td>
                  <td className="text-right" data-testid="admin-user-limit">
                    {formatInteger(row.limit)}
                    {row.overridden && <span className="text-muted-foreground ml-1">({text.ownLimit})</span>}
                  </td>
                  <td className="text-right">
                    {row.email && (
                      <Button
                        variant="ghost"
                        size="icon-xs"
                        aria-label={text.editLimitOf(row.email)}
                        data-testid="admin-user-edit"
                        onClick={() => row.email && onEdit(row.email)}
                      >
                        <Pencil />
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {data && pages > 1 && (
        <div className="flex items-center justify-end gap-2 text-xs">
          <Button
            variant="outline"
            size="xs"
            disabled={page === 0}
            data-testid="admin-users-prev"
            onClick={() => setPage(page - 1)}
          >
            <ChevronLeft />
            {text.prevPage}
          </Button>
          <span className="tabular-nums" data-testid="admin-users-page">
            {text.pageOf(page + 1, pages)}
          </span>
          <Button
            variant="outline"
            size="xs"
            disabled={page + 1 >= pages}
            data-testid="admin-users-next"
            onClick={() => setPage(page + 1)}
          >
            {text.nextPage}
            <ChevronRight />
          </Button>
        </div>
      )}
    </div>
  )
}

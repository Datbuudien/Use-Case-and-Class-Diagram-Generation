import { MAX_DAILY_TOKENS } from './api'

/** The ranges a report can be looked at over, in days ending today. */
export const RANGE_OPTIONS = [7, 30, 90] as const
export type RangeDays = (typeof RANGE_OPTIONS)[number]

/** Shared look of the tables of the dashboards. */
export const tableClass =
  'w-full border-collapse text-left text-xs [&_td]:border-t [&_td]:px-2 [&_td]:py-1.5 [&_th]:px-2 [&_th]:py-1.5 [&_th]:font-medium [&_th]:text-muted-foreground'

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

/** An email as typed, trimmed, or null when it cannot be one. The service compares emails case-insensitively. */
export function parseEmail(value: string): string | null {
  const trimmed = value.trim()
  return trimmed.length <= 320 && EMAIL.test(trimmed) ? trimmed : null
}

/** A whole number of tokens within the service's bounds, or null. */
export function parseLimit(value: string): number | null {
  const trimmed = value.trim()
  if (!/^\d+$/.test(trimmed)) return null
  const limit = Number(trimmed)
  return limit <= MAX_DAILY_TOKENS ? limit : null
}

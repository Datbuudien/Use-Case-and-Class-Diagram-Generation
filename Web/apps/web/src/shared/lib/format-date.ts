import { messages } from '@/messages'
import { localeTag } from './locale'

/** One formatter for the whole app: building an Intl formatter per render is slow and drifts between screens. */
const dateTime = new Intl.DateTimeFormat(localeTag, { dateStyle: 'short', timeStyle: 'short' })

export const formatDateTime = (iso: string): string => dateTime.format(new Date(iso))

const time = new Intl.DateTimeFormat(localeTag, { timeStyle: 'short' })

/** A time of today ("14:05"), or with its date when it is another day. */
export const formatTime = (value: string | number): string => {
  const date = new Date(value)
  return date.toDateString() === new Date().toDateString() ? time.format(date) : dateTime.format(date)
}

const relative = new Intl.RelativeTimeFormat(localeTag, { numeric: 'auto' })
const date = new Intl.DateTimeFormat(localeTag, { dateStyle: 'medium' })

const MINUTE = 60_000
const HOUR = 60 * MINUTE
const DAY = 24 * HOUR

/** Some languages start "yesterday" with a capital; here it always follows another word. */
const inSentence = (text: string): string => text.charAt(0).toLocaleLowerCase(localeTag) + text.slice(1)

/** How long ago, in words ("2 giờ trước"); after a month the date says more than a count of days. */
export function formatRelative(iso: string, now: number = Date.now()): string {
  const elapsed = Math.max(0, now - new Date(iso).getTime())
  if (elapsed < MINUTE) return messages.app.justNow
  if (elapsed < HOUR) return relative.format(-Math.floor(elapsed / MINUTE), 'minute')
  if (elapsed < DAY) return relative.format(-Math.floor(elapsed / HOUR), 'hour')
  if (elapsed < 30 * DAY) return inSentence(relative.format(-Math.floor(elapsed / DAY), 'day'))
  return date.format(new Date(iso))
}

const vietnam = new Intl.DateTimeFormat(localeTag, {
  dateStyle: 'short',
  timeStyle: 'short',
  timeZone: 'Asia/Ho_Chi_Minh',
})

/** A moment of the daily quota, which follows the days of Vietnam: in that zone whatever the computer's, and saying so. */
export const formatVietnamTime = (value: string | number): string => `${vietnam.format(new Date(value))} (GMT+7)`

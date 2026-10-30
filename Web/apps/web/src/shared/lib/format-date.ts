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

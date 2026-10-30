import { localeTag } from './locale'

// One formatter per kind of number, built once: Intl formatters are slow to build and drift between screens.
const integer = new Intl.NumberFormat(localeTag, { maximumFractionDigits: 0 })
const compact = new Intl.NumberFormat(localeTag, { notation: 'compact', maximumFractionDigits: 1 })
const percent = new Intl.NumberFormat(localeTag, { style: 'percent', maximumFractionDigits: 1 })
const seconds = new Intl.NumberFormat(localeTag, { minimumFractionDigits: 1, maximumFractionDigits: 1 })
const subSecond = new Intl.NumberFormat(localeTag, { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const secondsTick = new Intl.NumberFormat(localeTag, { maximumSignificantDigits: 3 })

/** Shown for a figure that does not exist, e.g. a rate over zero calls — never a misleading 0. */
export const NO_VALUE = '—'

export const formatInteger = (value: number): string => integer.format(value)

/** For axis ticks, where "12 N" reads faster than "12.000". */
export const formatCompact = (value: number): string => compact.format(value)

/** A fraction between 0 and 1 as a percentage; null when there was nothing to divide by. */
export const formatPercent = (value: number | null): string => (value === null ? NO_VALUE : percent.format(value))

/**
 * A duration in milliseconds, in seconds: one decimal for a model call ("82,8"), two under a second ("0,05") so a
 * cached or mocked answer does not read as "0,1" or "0,0".
 */
export const formatSeconds = (ms: number | null): string =>
  ms === null ? NO_VALUE : (ms < 1000 ? subSecond : seconds).format(ms / 1000)

/** Seconds on an axis: three significant digits keep neighbouring ticks apart at any scale ("0,015", "178"). */
export const formatSecondsTick = (ms: number): string => secondsTick.format(ms / 1000)

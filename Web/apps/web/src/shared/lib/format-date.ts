/** One formatter for the whole app: building an Intl formatter per render is slow and drifts between screens. */
const dateTime = new Intl.DateTimeFormat('vi-VN', { dateStyle: 'short', timeStyle: 'short' })

export const formatDateTime = (iso: string): string => dateTime.format(new Date(iso))

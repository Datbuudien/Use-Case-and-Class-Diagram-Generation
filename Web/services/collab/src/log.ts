/**
 * One JSON object per line, so the logs of this service read like the logs of the Java services next to it.
 *
 * <p>Nothing here ever receives a token: what is logged about a connection is the user, the project and the reason a
 * request was refused.
 */
type Level = 'info' | 'warn' | 'error'

type Fields = Record<string, unknown>

const write = (level: Level, message: string, fields: Fields = {}) => {
  const line = JSON.stringify({ '@timestamp': new Date().toISOString(), level, message, ...fields })
  if (level === 'error') process.stderr.write(`${line}\n`)
  else process.stdout.write(`${line}\n`)
}

export const log = {
  info: (message: string, fields?: Fields) => write('info', message, fields),
  warn: (message: string, fields?: Fields) => write('warn', message, fields),
  error: (message: string, error?: unknown, fields?: Fields) =>
    write('error', message, { ...fields, error: error instanceof Error ? error.message : String(error ?? '') }),
}

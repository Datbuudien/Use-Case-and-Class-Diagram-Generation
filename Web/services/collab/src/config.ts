import { z } from 'zod'

/**
 * Everything the service needs from the environment, checked once at start-up: a server that is missing a setting
 * should refuse to start rather than fail on the first person who opens a diagram.
 */
export const ConfigSchema = z.object({
  PORT: z.coerce.number().int().min(0).max(65535).default(1234),
  /**
   * The internal HTTP API lives on a port of its own so that exposing the WebSocket port never exposes it too. It is
   * not published to the host and the gateway answers 404 to every `/internal` path.
   */
  INTERNAL_PORT: z.coerce.number().int().min(0).max(65535).default(1235),
  /** Shared with the services allowed to call the internal API; compared in constant time on every request. */
  INTERNAL_TOKEN: z.string().min(32),
  DATABASE_URL: z.string().min(1),
  /**
   * The key set of the auth service; collaboration tokens are verified against it. The protocol is checked because
   * `z.url()` alone accepts `auth:8081` — a valid URI whose scheme happens to be "auth" — which would only fail
   * later, when the first person tries to open a diagram.
   */
  JWKS_URL: z.url({ protocol: /^https?$/ }),
  JWT_ISSUER: z.string().min(1).default('uml-auth'),
  /** Access tokens for the REST API carry a different audience and must not open a socket. */
  COLLAB_AUDIENCE: z.string().min(1).default('uml-collab'),
  /**
   * Turns on the Redis extension, which lets several instances serve the same document. Left unset the service runs
   * alone, which is the normal case; see the note in docker-compose.yml about sticky routing.
   */
  REDIS_URL: z.string().min(1).optional(),
  /**
   * Turns on the consumer of `project.deleted`. Left unset the service keeps documents of deleted projects until
   * someone removes them, which is the right trade for a machine running without a broker.
   */
  RABBIT_URL: z.string().min(1).optional(),
  EVENTS_EXCHANGE: z.string().min(1).default('uml.events'),
  /** How long a document waits after the last change before it is written, and the longest it may ever wait. */
  STORE_DEBOUNCE_MS: z.coerce.number().int().min(0).default(3_000),
  STORE_MAX_DEBOUNCE_MS: z.coerce.number().int().min(0).default(10_000),
  /**
   * How long an AI batch stays in the document. The browser only marks recent ones, so older records are dead weight
   * that would otherwise grow the document of a busy project forever.
   */
  AI_BATCH_TTL_MS: z.coerce
    .number()
    .int()
    .min(0)
    .default(60 * 60 * 1000),
  /** A body larger than this is refused before it is read into memory. */
  MAX_BODY_BYTES: z.coerce
    .number()
    .int()
    .min(1024)
    .default(1024 * 1024),
  /** A document larger than this is refused rather than allowed to exhaust the server. */
  MAX_MESSAGE_BYTES: z.coerce
    .number()
    .int()
    .min(1024)
    .default(2 * 1024 * 1024),
})

export type Config = z.infer<typeof ConfigSchema>

export function loadConfig(env: NodeJS.ProcessEnv = process.env): Config {
  // Docker Compose writes an empty string for a variable that was never set (`REDIS_URL: ${COLLAB_REDIS_URL:-}`),
  // which is how the environment says "absent" — not a value of length zero.
  const provided = Object.fromEntries(Object.entries(env).filter(([, value]) => value !== ''))
  const parsed = ConfigSchema.safeParse(provided)
  if (parsed.success) return parsed.data
  const problems = parsed.error.issues.map((issue) => `${issue.path.join('.')}: ${issue.message}`).join('\n  ')
  throw new Error(`The collaboration server is not configured:\n  ${problems}`)
}

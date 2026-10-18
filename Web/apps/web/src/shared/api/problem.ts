import { z } from 'zod'

/**
 * RFC 9457. Every service of the platform, and the gateway itself, answers a failure with this shape, so the web app
 * needs one error type for all of them.
 */
export const ProblemDetailSchema = z.object({
  type: z.string().optional(),
  title: z.string().optional(),
  status: z.number().optional(),
  detail: z.string().optional(),
  errors: z.array(z.object({ field: z.string(), message: z.string() })).optional(),
  /** quota-exceeded: when the daily AI token quota starts over. */
  resetsAt: z.string().optional(),
})

export type ProblemDetail = z.infer<typeof ProblemDetailSchema>

/** The last segment of `type` is the stable code: …/problems/invalid-credentials → `invalid-credentials`. */
export function problemCode(problem: ProblemDetail | null): string | null {
  if (!problem?.type) return null
  const code = problem.type.slice(problem.type.lastIndexOf('/') + 1)
  return code === '' ? null : code
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly problem: ProblemDetail | null,
  ) {
    super(problem?.detail ?? problem?.title ?? `HTTP ${status}`)
    this.name = 'ApiError'
  }

  get code(): string | null {
    return problemCode(this.problem)
  }
}

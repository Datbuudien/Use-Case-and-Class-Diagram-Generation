import { describe, expect, it } from 'vitest'
import { nextQuotaReset } from './use-ai-job'

describe('nextQuotaReset', () => {
  it('is the next midnight in Vietnam, the day the services count the quota by', () => {
    // Same vector as the AI service and the gateway: 17:30 UTC is already the next day in Vietnam.
    expect(nextQuotaReset(Date.parse('2026-09-15T17:30:00Z'))).toBe('2026-09-16T17:00:00.000Z')
    expect(nextQuotaReset(Date.parse('2026-09-15T16:59:00Z'))).toBe('2026-09-15T17:00:00.000Z')
  })
})

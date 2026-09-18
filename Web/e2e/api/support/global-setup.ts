import { request } from '@playwright/test'
import { gatewayUrl } from '../../playwright.api.config'

/**
 * Fails early, and with an instruction, when the platform is not running. Without this the whole suite would fail
 * with a wall of connection errors that say nothing about what to do.
 */
export default async function globalSetup(): Promise<void> {
  const context = await request.newContext({ baseURL: gatewayUrl })
  try {
    const health = await context.get('/actuator/health/readiness', { timeout: 5_000 })
    if (!health.ok()) throw new Error(`readiness answered ${health.status()}`)
  } catch (cause) {
    throw new Error(`The gateway is not answering at ${gatewayUrl}. Start the platform first:\n  npm run stack:up`, {
      cause,
    })
  } finally {
    await context.dispose()
  }
}

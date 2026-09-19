import { request } from '@playwright/test'
import { webUrl } from '../../playwright.stack.config'

/**
 * Fails early, and with an instruction, when the stack is not running. Without this the suite would fail with a wall
 * of connection errors that say nothing about what to do.
 */
export default async function globalSetup(): Promise<void> {
  const context = await request.newContext({ baseURL: webUrl })
  try {
    const page = await context.get('/', { timeout: 10_000 })
    if (!page.ok()) throw new Error(`the web app answered ${page.status()}`)
    // The same origin has to reach the gateway, or nothing else in this suite can work. Anonymous, so 401 is the
    // right answer and anything else (404, 502) means the proxy or the gateway is not where it should be.
    const api = await context.get('/api/projects', { timeout: 10_000 })
    if (api.status() !== 401) throw new Error(`/api/projects answered ${api.status()}, expected 401`)
  } catch (cause) {
    throw new Error(`The platform is not answering at ${webUrl}. Start it first:\n  npm run stack:e2e`, { cause })
  } finally {
    await context.dispose()
  }
}

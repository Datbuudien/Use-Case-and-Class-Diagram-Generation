import { fileURLToPath } from 'node:url'
import { defineConfig } from '@playwright/test'

/**
 * The API suite talks to the running platform through the gateway and nothing else — no browser, no dev server, and
 * never a service port: if a call here could only succeed by reaching auth or project directly, the gateway is not
 * doing its job.
 *
 * Start the platform first: `npm run stack:up`.
 */
export const gatewayUrl = process.env.E2E_GATEWAY_URL ?? 'http://localhost:8080'

export default defineConfig({
  testDir: './api',
  timeout: 30_000,
  forbidOnly: Boolean(process.env.CI),
  retries: 0,
  // One at a time on purpose. Every test registers and signs in, and the gateway limits /api/auth/** per address:
  // several workers from one machine look exactly like somebody guessing passwords, and get the 429 they deserve.
  workers: 1,
  reporter: [['list']],
  globalSetup: fileURLToPath(new URL('./api/support/global-setup.ts', import.meta.url)),
  use: {
    baseURL: gatewayUrl,
    extraHTTPHeaders: { 'Content-Type': 'application/json' },
    trace: 'retain-on-failure',
  },
})

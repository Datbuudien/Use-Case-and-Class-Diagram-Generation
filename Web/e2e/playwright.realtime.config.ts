import { fileURLToPath } from 'node:url'
import { defineConfig, devices } from '@playwright/test'

/**
 * The realtime suite: real browsers against the whole platform. It needs both the stack and the web app, so it is
 * not part of `npm run e2e` (which deliberately runs without a backend and therefore runs in CI).
 *
 * Start the platform first: `npm run stack:up`, then `npm run test:realtime`.
 */
export const gatewayUrl = process.env.E2E_GATEWAY_URL ?? 'http://localhost:8080'

// Naming an address says the app is already being served — by `npm run stack:e2e`, or by a dev server somebody
// started by hand. Without one, this config starts the dev server itself.
const servedElsewhere = Boolean(process.env.E2E_BASE_URL)
const baseURL = process.env.E2E_BASE_URL ?? 'http://localhost:5173'
const onCi = Boolean(process.env.CI)

export default defineConfig({
  testDir: './realtime',
  // Three browser contexts, a document that has to travel between them, and a reload: slower than a smoke test.
  timeout: 120_000,
  forbidOnly: onCi,
  retries: 0,
  // One at a time: every test registers accounts, and the gateway limits the auth endpoints per address.
  workers: 1,
  reporter: [['list']],
  globalSetup: fileURLToPath(new URL('./realtime/support/global-setup.ts', import.meta.url)),
  use: {
    baseURL,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'], viewport: { width: 1400, height: 900 } } }],
  // The browser talks to the platform through this dev server, never to the gateway directly: the refresh cookie is
  // SameSite=Strict, and the collaboration socket is proxied on the same origin (see apps/web/vite.config.ts).
  ...(servedElsewhere
    ? {}
    : {
        webServer: {
          command: 'npm run dev -w apps/web',
          cwd: fileURLToPath(new URL('..', import.meta.url)),
          url: `${baseURL}/login`,
          reuseExistingServer: !onCi,
          timeout: 120_000,
          env: { VITE_GATEWAY_URL: gatewayUrl },
        },
      }),
})

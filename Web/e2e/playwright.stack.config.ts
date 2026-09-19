import { fileURLToPath } from 'node:url'
import { defineConfig, devices } from '@playwright/test'

/**
 * The whole platform from docker compose, and the web app as it is deployed: a production build behind nginx, which
 * also proxies the API and the collaboration socket, so the browser only ever talks to one origin. No Vite dev
 * server, no mock of anything.
 *
 *   npm run stack:e2e     # the stack, including the web app
 *   npm run test:flow
 *   npm run stack:e2e:down
 */
export const webUrl = process.env.E2E_BASE_URL ?? `http://localhost:${process.env.E2E_WEB_PORT ?? '5180'}`

const onCi = Boolean(process.env.CI)

export default defineConfig({
  testDir: './full-flow',
  // Two browser contexts, several page loads, a document travelling between them and a download: this is the long
  // one of the suites.
  timeout: 180_000,
  forbidOnly: onCi,
  retries: 0,
  // One at a time. Every test registers accounts, and the gateway limits the auth endpoints per address — which,
  // with one nginx in front of it, is the same address for every browser here.
  workers: 1,
  reporter: onCi ? [['github'], ['list'], ['html', { open: 'never' }]] : [['list']],
  globalSetup: fileURLToPath(new URL('./full-flow/support/global-setup.ts', import.meta.url)),
  use: {
    baseURL: webUrl,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: 'retain-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'], viewport: { width: 1600, height: 1000 } } }],
})

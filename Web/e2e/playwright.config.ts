import { fileURLToPath } from 'node:url'
import { defineConfig, devices } from '@playwright/test'

const baseURL = process.env.E2E_BASE_URL ?? 'http://localhost:5173'
const onCi = Boolean(process.env.CI)

export default defineConfig({
  testDir: './tests',
  timeout: 60_000,
  forbidOnly: onCi,
  retries: onCi ? 1 : 0,
  workers: 1,
  reporter: onCi ? [['github'], ['html', { open: 'never' }]] : [['list']],
  use: {
    baseURL,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'], viewport: { width: 1600, height: 1000 } } }],
  // The editor smoke test needs no backend: the Vite dev server serves the local playground.
  webServer: {
    command: 'npm run dev -w apps/web',
    cwd: fileURLToPath(new URL('..', import.meta.url)),
    url: `${baseURL}/playground`,
    reuseExistingServer: !onCi,
    timeout: 120_000,
  },
})

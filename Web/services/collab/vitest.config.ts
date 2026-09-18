import { defineConfig } from 'vitest/config'

export default defineConfig({
  test: {
    environment: 'node',
    include: ['src/**/*.test.ts', 'test/**/*.test.ts'],
    // The integration tests start a Postgres container and a real server; the default 5 s is not enough.
    testTimeout: 60_000,
    hookTimeout: 120_000,
  },
})

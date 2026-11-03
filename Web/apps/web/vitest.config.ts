import { defineConfig, mergeConfig } from 'vitest/config'
import viteConfig from './vite.config.ts'

export default mergeConfig(
  viteConfig,
  defineConfig({
    test: {
      environment: 'jsdom',
      include: ['src/**/*.test.{ts,tsx}'],
      setupFiles: ['./src/test/setup.ts'],
      // Stylesheets are not applied in jsdom; a test that reads one as text (`?raw`) still gets its content.
      css: { include: [/\.css\?raw$/] },
    },
  }),
)

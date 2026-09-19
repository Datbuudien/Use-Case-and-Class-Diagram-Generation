import { fileURLToPath } from 'node:url'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
  },
  server: {
    port: 5173,
    strictPort: true,
    // Only while testing: a test reads the dataset samples (ml/schema/samples) where they live instead of copying
    // them. The monorepo root is what Vite allows by default; this adds that one directory, and only under Vitest,
    // so the dev server never serves anything above this workspace.
    ...(process.env.VITEST
      ? {
          fs: {
            allow: [
              fileURLToPath(new URL('../..', import.meta.url)),
              fileURLToPath(new URL('../../../ml/schema/samples', import.meta.url)),
            ],
          },
        }
      : {}),
    // The API is reached through this origin, not through localhost:8080 directly: the refresh cookie is
    // SameSite=Strict, so a cross-site call would never carry it and every reload would sign the user out.
    proxy: {
      '/api': { target: process.env.VITE_GATEWAY_URL ?? 'http://localhost:8080', changeOrigin: false },
      '/ws': { target: process.env.VITE_GATEWAY_URL ?? 'http://localhost:8080', ws: true },
    },
  },
})

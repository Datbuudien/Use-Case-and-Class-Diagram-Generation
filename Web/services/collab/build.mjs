import { build } from 'esbuild'

/**
 * Bundles the service into one file for the image.
 *
 * <p>A bundler rather than `tsc` because `@uml/diagram-core` is published as TypeScript source: Node cannot import
 * it at runtime, and a plain compile would leave an import to a `.ts` file inside node_modules. Bundling inlines the
 * shared code, which also means the editor and this server run the exact same document logic.
 *
 * <p>Dependencies are bundled too, so the image carries one file and no node_modules: a monorepo install inside a
 * container would otherwise need every workspace manifest and pull in the front-end's dependencies as well. The
 * optional native add-ons of pg and ws stay external — they are absent at runtime and fall back to pure JS.
 */
await build({
  entryPoints: ['src/main.ts'],
  outfile: 'dist/server.js',
  bundle: true,
  platform: 'node',
  target: 'node22',
  format: 'esm',
  sourcemap: true,
  // Several of these dependencies are CommonJS and call require() at runtime, which an ES module bundle has no
  // definition for. Handing them Node's own require keeps them working.
  banner: {
    js: [
      "import { createRequire as __createRequire } from 'node:module'",
      'const require = __createRequire(import.meta.url)',
    ].join('\n'),
  },
  external: ['pg-native', 'bufferutil', 'utf-8-validate'],
  logLevel: 'info',
})

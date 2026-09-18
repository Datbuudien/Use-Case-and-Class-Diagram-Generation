/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Address of the collaboration socket when it is not a path on the origin serving the app (see collab-url.ts). */
  readonly VITE_COLLAB_WS_URL?: string
  /** Gateway the dev server proxies to; read by vite.config.ts, not by the app. */
  readonly VITE_GATEWAY_URL?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}

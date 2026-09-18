/**
 * Address of the collaboration socket. It is a path on the origin the app is served from, never a host of its own:
 * the gateway is the single entry point and matches exactly `/ws/collab` (the document name travels in the protocol,
 * not in the path). In development the Vite server proxies that path to the gateway.
 */
const COLLAB_PATH = '/ws/collab'

export function collabWsUrl(origin: string, override?: string): string {
  if (override !== undefined && override !== '') return override
  const url = new URL(COLLAB_PATH, origin)
  url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:'
  return url.toString().replace(/\/$/, '')
}

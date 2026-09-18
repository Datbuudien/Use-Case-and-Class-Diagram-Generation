import { loadConfig } from './config'
import { createPool, migrate } from './db'
import { log } from './log'
import { createCollabServer } from './server'

const config = loadConfig()
const db = createPool(config.DATABASE_URL)

await migrate(db)

const server = createCollabServer({ config, db })
const hocuspocus = await server.listen()
log.info('collaboration server listening', { port: server.address.port })

/**
 * On the way out, write what has not been written yet. Without the flush, up to STORE_DEBOUNCE_MS of everybody's
 * work would be lost on an ordinary restart or redeploy.
 */
for (const signal of ['SIGINT', 'SIGTERM'] as const) {
  process.once(signal, () => {
    void (async () => {
      log.info('shutting down', { signal })
      try {
        hocuspocus.flushPendingStores()
        await server.destroy()
        await db.end()
      } catch (error) {
        log.error('shutdown did not finish cleanly', error)
      }
      process.exit(0)
    })()
  })
}

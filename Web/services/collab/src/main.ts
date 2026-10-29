import { loadConfig } from './config'
import { createPool, migrate } from './db'
import { startEventConsumer } from './events'
import { createInternalApi } from './internal-api'
import { log } from './log'
import { createPeers } from './peers'
import { createCollabServer } from './server'

const config = loadConfig()
const db = createPool(config.DATABASE_URL)

await migrate(db)

const server = createCollabServer({ config, db })
const hocuspocus = await server.listen()
log.info('collaboration server listening', { port: server.address.port })

// A second server, on a port of its own, for the calls that come from inside the network rather than from a browser.
const peers = await createPeers(server)
const internal = createInternalApi({ config, db, server, peers })
await new Promise<void>((ready) => internal.listen(config.INTERNAL_PORT, ready))
log.info('internal API listening', { port: config.INTERNAL_PORT })

const events = await startEventConsumer({ server, db, config })

/**
 * On the way out, write what has not been written yet. Without the flush, up to STORE_DEBOUNCE_MS of everybody's
 * work would be lost on an ordinary restart or redeploy.
 */
for (const signal of ['SIGINT', 'SIGTERM'] as const) {
  process.once(signal, () => {
    void (async () => {
      log.info('shutting down', { signal })
      try {
        await events?.stop()
        internal.close()
        await peers.stop()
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

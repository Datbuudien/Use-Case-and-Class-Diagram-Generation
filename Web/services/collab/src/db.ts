import { readFile, readdir } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import pg from 'pg'
import { log } from './log'

export type Db = pg.Pool

/** Every statement of this service runs in the `collab` schema; the role has no rights anywhere else. */
export function createPool(databaseUrl: string): Db {
  return new pg.Pool({ connectionString: databaseUrl, options: '-c search_path=collab' })
}

const MIGRATIONS_DIR = fileURLToPath(new URL('../migrations', import.meta.url))

/**
 * Applies the SQL files in `migrations/` in name order, once each, inside a transaction, and records them. Small on
 * purpose: the schema of this service is two tables, and a migration framework would be more moving parts than the
 * thing it manages.
 *
 * <p>A file that has already been applied is never read again, so an applied migration must be treated as immutable —
 * a change to the schema is a new file.
 */
export async function migrate(db: Db, directory = MIGRATIONS_DIR): Promise<string[]> {
  await db.query(`CREATE TABLE IF NOT EXISTS collab.schema_migrations (
    name text PRIMARY KEY,
    applied_at timestamptz NOT NULL DEFAULT now()
  )`)

  const files = (await readdir(directory)).filter((name) => name.endsWith('.sql')).sort()
  const applied = new Set(
    (await db.query<{ name: string }>('SELECT name FROM collab.schema_migrations')).rows.map((row) => row.name),
  )

  const ran: string[] = []
  for (const file of files) {
    if (applied.has(file)) continue
    const sql = await readFile(path.join(directory, file), 'utf8')
    const client = await db.connect()
    try {
      await client.query('BEGIN')
      await client.query(sql)
      await client.query('INSERT INTO collab.schema_migrations (name) VALUES ($1)', [file])
      await client.query('COMMIT')
      ran.push(file)
      log.info('applied migration', { migration: file })
    } catch (error) {
      await client.query('ROLLBACK')
      throw error
    } finally {
      client.release()
    }
  }
  return ran
}

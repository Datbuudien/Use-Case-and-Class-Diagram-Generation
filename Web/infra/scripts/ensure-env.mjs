// Prepares the local secrets of the stack:
//   - infra/.env from infra/.env.example, with every `change-me` placeholder replaced by a random secret;
//   - infra/secrets/jwt-{private,public}.pem, the RS256 key pair the auth service signs every token with.
// An existing infra/.env keeps every value it has; settings added to the example since it was created are appended
// (with fresh secrets), so a stack set up before a new setting still starts. Both files live outside git.
import { generateKeyPairSync, randomBytes } from 'node:crypto'
import { appendFileSync, chmodSync, existsSync, mkdirSync, readFileSync, statSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const infraDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const relative = (file) => path.relative(process.cwd(), file)

const secret = () => randomBytes(24).toString('hex')

/** The setting a line assigns, or null for comments and blank lines. */
const keyOf = (line) => (line.startsWith('#') || !line.includes('=') ? null : line.slice(0, line.indexOf('=')).trim())

/** A line of the example with its placeholder replaced by a random secret. */
function withSecret(line) {
  const key = keyOf(line)
  if (key === null) return line
  const value = line.slice(line.indexOf('=') + 1)
  if (value === 'change-me') return `${key}=${secret()}`
  if (value === 'sk-change-me') return `${key}=sk-${secret()}`
  return line
}

function ensureEnvFile() {
  const example = path.join(infraDir, '.env.example')
  const target = path.join(infraDir, '.env')
  const exampleLines = readFileSync(example, 'utf8').split('\n')

  if (!existsSync(target)) {
    writeFileSync(target, exampleLines.map(withSecret).join('\n'))
    console.log(`Created ${relative(target)} with random local secrets.`)
    return
  }

  const current = readFileSync(target, 'utf8')
  const present = new Set(current.split(/\r?\n/).map(keyOf).filter(Boolean))
  const missing = exampleLines.filter((line) => keyOf(line) !== null && !present.has(keyOf(line)))
  if (missing.length === 0) return
  const separator = current.endsWith('\n') ? '' : '\n'
  appendFileSync(target, `${separator}\n# Added from .env.example\n${missing.map(withSecret).join('\n')}\n`)
  // Names only: the values may be secrets.
  console.log(`Added ${missing.map(keyOf).join(', ')} to ${relative(target)}.`)
}

/**
 * The auth container runs as its own user (uid 1001) and reads the keys through a bind mount of the directory, which
 * keeps the owner and mode everything has here. A key or a directory only its owner may read cannot be opened in the
 * container on Linux or macOS — Docker Desktop on Windows ignores the mode, which is how it went unnoticed. These are
 * keys for a local stack, kept out of git; a real deployment gets its key from a secret store, not from this script.
 */
const READABLE = { file: 0o644, directory: 0o755 }

/** Widens the mode of what the container must read. The mode given when creating a file is narrowed by the umask. */
function makeReadable(target, mode) {
  // Windows has no such modes (a directory always reports 0666) and Docker Desktop does not apply them.
  if (process.platform === 'win32') return false
  if ((statSync(target).mode & 0o777 & mode) === mode) return false
  chmodSync(target, mode)
  return true
}

/** Same files as infra/scripts/gen-jwt-keys.sh, without needing openssl on the machine. */
function ensureJwtKeys() {
  const secretsDir = path.join(infraDir, 'secrets')
  const privateKeyFile = path.join(secretsDir, 'jwt-private.pem')
  const publicKeyFile = path.join(secretsDir, 'jwt-public.pem')

  if (!existsSync(privateKeyFile)) {
    const { privateKey, publicKey } = generateKeyPairSync('rsa', {
      modulusLength: 2048,
      privateKeyEncoding: { type: 'pkcs8', format: 'pem' },
      publicKeyEncoding: { type: 'spki', format: 'pem' },
    })
    mkdirSync(secretsDir, { recursive: true })
    writeFileSync(privateKeyFile, privateKey)
    writeFileSync(publicKeyFile, publicKey)
    console.log(`Created the JWT key pair in ${relative(secretsDir)} (delete both files to rotate).`)
  }

  // Also repairs keys made by an earlier version of this script, or by openssl under a strict umask.
  const widened = [
    makeReadable(secretsDir, READABLE.directory),
    ...[privateKeyFile, publicKeyFile].filter(existsSync).map((file) => makeReadable(file, READABLE.file)),
  ]
  if (widened.some(Boolean)) console.log(`Made ${relative(secretsDir)} readable by the auth container.`)
}

ensureEnvFile()
ensureJwtKeys()

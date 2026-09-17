// Prepares the local secrets of the stack:
//   - infra/.env from infra/.env.example, with every `change-me` placeholder replaced by a random secret;
//   - infra/secrets/jwt-{private,public}.pem, the RS256 key pair the auth service signs every token with.
// Existing files are never modified. Both live outside git.
import { generateKeyPairSync, randomBytes } from 'node:crypto'
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const infraDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const relative = (file) => path.relative(process.cwd(), file)

function ensureEnvFile() {
  const example = path.join(infraDir, '.env.example')
  const target = path.join(infraDir, '.env')
  if (existsSync(target)) return

  const secret = () => randomBytes(24).toString('hex')
  const content = readFileSync(example, 'utf8')
    .split('\n')
    .map((line) => {
      if (line.startsWith('#') || !line.includes('=')) return line
      const [key, value] = [line.slice(0, line.indexOf('=')), line.slice(line.indexOf('=') + 1)]
      if (value === 'change-me') return `${key}=${secret()}`
      if (value === 'sk-change-me') return `${key}=sk-${secret()}`
      return line
    })
    .join('\n')

  writeFileSync(target, content)
  console.log(`Created ${relative(target)} with random local secrets.`)
}

/** Same files as infra/scripts/gen-jwt-keys.sh, without needing openssl on the machine. */
function ensureJwtKeys() {
  const secretsDir = path.join(infraDir, 'secrets')
  const privateKeyFile = path.join(secretsDir, 'jwt-private.pem')
  const publicKeyFile = path.join(secretsDir, 'jwt-public.pem')
  if (existsSync(privateKeyFile)) return

  const { privateKey, publicKey } = generateKeyPairSync('rsa', {
    modulusLength: 2048,
    privateKeyEncoding: { type: 'pkcs8', format: 'pem' },
    publicKeyEncoding: { type: 'spki', format: 'pem' },
  })
  mkdirSync(secretsDir, { recursive: true })
  writeFileSync(privateKeyFile, privateKey, { mode: 0o600 })
  writeFileSync(publicKeyFile, publicKey)
  console.log(`Created the JWT key pair in ${relative(secretsDir)} (delete both files to rotate).`)
}

ensureEnvFile()
ensureJwtKeys()

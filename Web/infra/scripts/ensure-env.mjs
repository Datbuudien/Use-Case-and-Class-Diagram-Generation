// Create infra/.env from infra/.env.example on first run, replacing every `change-me` placeholder with a random secret.
// An existing infra/.env is never modified.
import { randomBytes } from 'node:crypto'
import { existsSync, readFileSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const infraDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const example = path.join(infraDir, '.env.example')
const target = path.join(infraDir, '.env')

if (existsSync(target)) process.exit(0)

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
console.log(`Created ${path.relative(process.cwd(), target)} with random local secrets.`)

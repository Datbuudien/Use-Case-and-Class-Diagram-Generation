// Run a Python script with the best available interpreter: Web/.venv first, then python3 / python / py.
// Usage: node scripts/python.mjs <script.py> [args...]
import { spawnSync } from 'node:child_process'
import { existsSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const webRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const venvCandidates = [
  path.join(webRoot, '.venv', 'Scripts', 'python.exe'),
  path.join(webRoot, '.venv', 'bin', 'python'),
]

const works = (command) => spawnSync(command, ['--version'], { stdio: 'ignore' }).status === 0

const interpreter = venvCandidates.find((candidate) => existsSync(candidate)) ?? ['python3', 'python', 'py'].find(works)

if (!interpreter) {
  console.error('No Python interpreter found. Run `npm run setup:python` (needs Python 3.11+).')
  process.exit(1)
}

const [script, ...args] = process.argv.slice(2)
if (!script) {
  console.error('Usage: node scripts/python.mjs <script.py> [args...]')
  process.exit(1)
}

const result = spawnSync(interpreter, [script, ...args], { stdio: 'inherit' })
process.exit(result.status ?? 1)

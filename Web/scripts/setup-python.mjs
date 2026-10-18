// Create Web/.venv and install the IR contract package (uml_schema, editable, with its test extra) used to generate
// the parity fixtures, then the AI service (editable, with its dev extra) on top of the same package.
import { spawnSync } from 'node:child_process'
import { existsSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const webRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const repoRoot = path.resolve(webRoot, '..')
const sourceDir = process.env.UML_IR_SOURCE_DIR ?? path.join(repoRoot, 'ml', 'schema')
const pyproject = path.join(sourceDir, 'pyproject.toml')
const venv = path.join(webRoot, '.venv')

const run = (command, args) => {
  const result = spawnSync(command, args, { stdio: 'inherit' })
  if (result.status !== 0) process.exit(result.status ?? 1)
}

const bootstrap = ['py', 'python3', 'python'].find((c) => spawnSync(c, ['--version'], { stdio: 'ignore' }).status === 0)
if (!bootstrap) {
  console.error('Python 3.11+ is required (py / python3 / python not found).')
  process.exit(1)
}
if (!existsSync(pyproject)) {
  console.error(`IR contract package not found: ${pyproject}`)
  process.exit(1)
}

if (!existsSync(venv)) run(bootstrap, ['-m', 'venv', venv])
const python =
  process.platform === 'win32' ? path.join(venv, 'Scripts', 'python.exe') : path.join(venv, 'bin', 'python')
run(python, ['-m', 'pip', 'install', '--quiet', '--upgrade', 'pip'])
run(python, ['-m', 'pip', 'install', '--quiet', '--editable', `${sourceDir}[dev]`])
run(python, ['-m', 'pip', 'install', '--quiet', '--editable', `${path.join(webRoot, 'services', 'ai')}[dev]`])
console.log(`Python environment ready: ${python}`)

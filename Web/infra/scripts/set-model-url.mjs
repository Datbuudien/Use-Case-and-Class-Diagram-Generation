// Points the stack at an Ollama server that runs the fine-tuned model, e.g. the Kaggle notebook
// ml/serve/kaggle_serve_ollama.ipynb behind a Cloudflare quick tunnel (a new URL on every run).
//   1. checks that <url>/api/version answers and that the model is listed by <url>/api/tags;
//   2. writes OLLAMA_BASE_URL and UML_LITELLM_MODEL into infra/.env (other lines are left untouched, nothing is printed
//      from the file);
//   3. if the litellm container is running, recreates it so it reads the new values.
// Usage: npm run model:url -- https://xxxx.trycloudflare.com [--model uml-qwen3-8b:v1.1]
//        npm run model:url -- --local          (back to the native Ollama on this machine)
import { execFileSync } from 'node:child_process'
import { existsSync, readFileSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const infraDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const envFile = path.join(infraDir, '.env')
const args = process.argv.slice(2)
const option = (name, fallback) => {
  const index = args.indexOf(`--${name}`)
  return index >= 0 ? args[index + 1] : fallback
}
const model = option('model', 'uml-qwen3-8b:v1.1')
const LOCAL = 'http://host.docker.internal:11434'

function setEnv(text, key, value) {
  const line = `${key}=${value}`
  const pattern = new RegExp(`^${key}=.*$`, 'm')
  return pattern.test(text) ? text.replace(pattern, line) : `${text.replace(/\n*$/, '\n')}${line}\n`
}

async function check(url) {
  const version = await fetch(`${url}/api/version`, { signal: AbortSignal.timeout(20_000) }).catch((error) => {
    throw new Error(`cannot reach Ollama at ${url} (${error.cause?.code ?? error.message}): is the server/tunnel up?`)
  })
  if (!version.ok) throw new Error(`${url}/api/version answered ${version.status}`)
  const tags = await (await fetch(`${url}/api/tags`, { signal: AbortSignal.timeout(20_000) })).json()
  const names = (tags.models ?? []).map((m) => m.name)
  if (!names.includes(model)) throw new Error(`model ${model} not found on ${url} (has: ${names.join(', ') || 'none'})`)
  console.log(`ok: Ollama ${(await version.json()).version} at ${url} serves ${model}`)
}

async function main() {
  const local = args.includes('--local')
  const url = local ? LOCAL : (args.find((a) => /^https?:\/\//.test(a)) ?? '').replace(/\/+$/, '')
  if (!url) throw new Error('usage: npm run model:url -- https://xxxx.trycloudflare.com   (or --local)')
  if (!existsSync(envFile)) throw new Error(`${envFile} not found: run npm run stack:env first`)
  await check(local ? 'http://localhost:11434' : url)

  let text = readFileSync(envFile, 'utf8')
  text = setEnv(text, 'OLLAMA_BASE_URL', url)
  text = setEnv(text, 'UML_LITELLM_MODEL', `ollama_chat/${model}`)
  writeFileSync(envFile, text)
  console.log(`infra/.env: OLLAMA_BASE_URL=${url}, UML_LITELLM_MODEL=ollama_chat/${model}`)

  const compose = ['compose', '-f', path.join(infraDir, 'docker-compose.yml'), '--env-file', envFile]
  let running
  try {
    running = execFileSync('docker', [...compose, 'ps', '--status', 'running', '--services'], { encoding: 'utf8' })
  } catch {
    console.log('docker not reachable: start the stack later and it will use the new URL')
    return
  }
  if (running.split(/\r?\n/).includes('litellm')) {
    execFileSync('docker', [...compose, 'up', '-d', '--no-deps', 'litellm'], { stdio: 'inherit' })
    console.log('litellm recreated with the new model URL')
  } else {
    console.log('litellm is not running: the next npm run stack:up uses the new URL')
  }
}

main().catch((error) => {
  console.error(error.message)
  process.exitCode = 1
})

// Registers the fine-tuned GGUF with Ollama and checks it end to end.
//   1. reads FROM / PARAMETER from infra/ollama/Modelfile. The chat template is the Qwen3 Jinja template stored in the
//      GGUF (Ollama uses it); it matches training only when a request sends `think: false` (empty think block);
//   2. uploads the GGUF as a blob and creates the model through the Ollama HTTP API, so it works the same with a
//      native Ollama and with the `ollama` compose profile (no CLI needed);
//   3. smoke test: one held-out test record per task from the released dataset, sent with the exact training
//      messages; the answer must parse as JSON (exact match with the reference is reported, not required).
// Usage: npm run ollama:create [-- --gguf <path>] [--name uml-qwen3-8b:v1.1] [--skip-smoke | --smoke-only]
// --smoke-only: the model already exists on that Ollama (e.g. the Kaggle server behind a tunnel); only run the smoke test.
// Ollama address: OLLAMA_HOST (default http://localhost:11434).
import { createHash } from 'node:crypto'
import { createReadStream, existsSync, readFileSync, statSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const infraDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const repoRoot = path.resolve(infraDir, '..', '..')
const modelfilePath = path.join(infraDir, 'ollama', 'Modelfile')
const datasetDir = path.join(repoRoot, 'ml', 'data-pipeline', 'datasets', 'uml-v1.1.0')

const args = process.argv.slice(2)
const option = (name, fallback) => {
  const index = args.indexOf(`--${name}`)
  return index >= 0 ? args[index + 1] : fallback
}
const host = (process.env.OLLAMA_HOST ?? 'http://localhost:11434').replace(/\/$/, '')
const modelName = option('name', 'uml-qwen3-8b:v1.1')

function parseModelfile(text) {
  const from = /^FROM (.+)$/m.exec(text)?.[1].trim()
  if (!from) throw new Error(`${modelfilePath}: missing FROM`)
  const parameters = {}
  for (const [, key, raw] of text.matchAll(/^PARAMETER (\S+) (.+)$/gm)) {
    const value = raw.startsWith('"') ? JSON.parse(raw) : Number.isNaN(Number(raw)) ? raw : Number(raw)
    if (key === 'stop') parameters.stop = [...(parameters.stop ?? []), value]
    else parameters[key] = value
  }
  return { from, parameters }
}

async function ollama(route, body) {
  const response = await fetch(`${host}${route}`, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(body),
  })
  const text = await response.text()
  if (!response.ok) throw new Error(`${route} ${response.status}: ${text.slice(0, 400)}`)
  const lines = text.trim().split('\n').filter(Boolean)
  return JSON.parse(lines.at(-1))
}

// Streams the answer: a non-streaming call on a slow laptop exceeds Node's 5-minute header timeout.
async function chat(messages) {
  const response = await fetch(`${host}/api/chat`, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ model: modelName, messages, stream: true, think: false }),
  })
  if (!response.ok) throw new Error(`/api/chat ${response.status}: ${(await response.text()).slice(0, 400)}`)
  const decoder = new TextDecoder()
  let buffer = ''
  let content = ''
  let last = {}
  for await (const chunk of response.body) {
    buffer += decoder.decode(chunk, { stream: true })
    const lines = buffer.split('\n')
    buffer = lines.pop()
    for (const line of lines.filter(Boolean)) {
      last = JSON.parse(line)
      content += last.message?.content ?? ''
    }
  }
  if (buffer.trim()) {
    last = JSON.parse(buffer)
    content += last.message?.content ?? ''
  }
  return { ...last, content }
}

async function sha256(file) {
  const hash = createHash('sha256')
  for await (const chunk of createReadStream(file)) hash.update(chunk)
  return hash.digest('hex')
}

async function uploadBlob(file, digest) {
  const exists = await fetch(`${host}/api/blobs/sha256:${digest}`, { method: 'HEAD' })
  if (exists.ok) return
  const response = await fetch(`${host}/api/blobs/sha256:${digest}`, {
    method: 'POST',
    body: createReadStream(file),
    duplex: 'half',
    headers: { 'content-length': String(statSync(file).size) },
  })
  if (!response.ok) throw new Error(`blob upload ${response.status}: ${await response.text()}`)
}

function smokeRecords() {
  const records = readFileSync(path.join(datasetDir, 'records.jsonl'), 'utf8').trim().split('\n').map(JSON.parse)
  const test = readFileSync(path.join(datasetDir, 'test.jsonl'), 'utf8').trim().split('\n').map(JSON.parse)
  const seen = new Set()
  const picked = []
  for (const meta of records) {
    if (meta.split !== 'test' || seen.has(meta.task)) continue
    seen.add(meta.task)
    picked.push({ task: meta.task, record: test[meta.line - 1] })
  }
  return picked
}

async function createModel() {
  const { from, parameters } = parseModelfile(readFileSync(modelfilePath, 'utf8'))
  const gguf = path.resolve(option('gguf', path.resolve(path.dirname(modelfilePath), from)))
  if (!existsSync(gguf)) {
    throw new Error(
      `GGUF not found: ${gguf}\nDownload it from the Kaggle notebook output into infra/ollama/models/ or pass --gguf <path>.`,
    )
  }
  console.log(`hashing ${path.basename(gguf)} (${(statSync(gguf).size / 2 ** 30).toFixed(2)} GiB)…`)
  const digest = await sha256(gguf)
  console.log('uploading blob…')
  await uploadBlob(gguf, digest)
  const created = await ollama('/api/create', {
    model: modelName,
    files: { [path.basename(gguf)]: `sha256:${digest}` },
    parameters,
    stream: false,
  })
  console.log(`created ${modelName}: ${created.status}`)
  console.log(`set UML_LITELLM_MODEL=ollama_chat/${modelName} in infra/.env, then restart litellm`)
}

async function main() {
  await fetch(`${host}/api/version`)
    .then((r) => r.json())
    .then((v) => console.log(`Ollama ${v.version} at ${host}`))
  if (!args.includes('--smoke-only')) await createModel()

  if (args.includes('--skip-smoke')) return
  if (!existsSync(datasetDir)) {
    console.log(`smoke test skipped: ${datasetDir} not found`)
    return
  }
  let failures = 0
  for (const { task, record } of smokeRecords()) {
    const started = Date.now()
    const reply = await chat(record.messages.slice(0, -1))
    const content = reply.content.trim()
    let valid = true
    try {
      JSON.parse(content)
    } catch {
      valid = false
      failures += 1
    }
    const exact = content === record.messages.at(-1).content
    console.log(
      `${task.padEnd(8)} validJson=${valid} exact=${exact} tokens=${reply.prompt_eval_count}+${reply.eval_count} ` +
        `${((Date.now() - started) / 1000).toFixed(1)}s (${(reply.eval_count / (reply.eval_duration / 1e9)).toFixed(1)} tok/s)`,
    )
    if (!valid) console.log(`  output starts: ${content.slice(0, 200)}`)
  }
  if (failures) {
    console.error(`${failures} task(s) returned invalid JSON — check that requests send think: false (training format)`)
    process.exitCode = 1
  }
}

main().catch((error) => {
  console.error(error.message)
  process.exitCode = 1
})

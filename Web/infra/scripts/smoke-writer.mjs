// Smoke test of the requirements writer through LiteLLM (alias `uml-writer`), the way the AI service calls it: the AI
// service's virtual key, `reasoning_effort: "none"` (LiteLLM → `think: false`), streamed, cache bypassed.
//   1. a short draft request → plain text, no <think> block and no reasoning, answered by `uml-writer-ollama` (no
//      fallback). LiteLLM moves a <think>…</think> block out of `content` into `reasoning_content`, so an empty
//      reasoning_content is what proves thinking was off, not the absence of <think> in the text;
//   2. the same request without `reasoning_effort` → reports how much reasoning came back, which shows why every call
//      must send it (informative, never fails);
//   3. one call to `uml-default` → still answers (the fine-tuned model is unaffected);
//   4. (W15.4) one call to `uml-writer-ft` with the fine-tuned writer's own prompt (ml/prompts/writer_ft.json, rendered
//      as training did) → plain text without thinking, answered by `uml-writer-ft-ollama`. --no-writer-ft skips it.
// Needs the stack (at least litellm) up; reads LITELLM_AI_KEY from infra/.env and never prints it.
// Usage (in Web/): node infra/scripts/smoke-writer.mjs [--base http://localhost:4000] [--no-writer-ft]
import { readFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const infraDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const args = process.argv.slice(2)
const baseIndex = args.indexOf('--base')
const base = (baseIndex >= 0 ? args[baseIndex + 1] : 'http://localhost:4000').replace(/\/+$/, '')

function envValue(key) {
  const line = readFileSync(path.join(infraDir, '.env'), 'utf8')
    .split(/\r?\n/)
    .find((l) => l.startsWith(`${key}=`))
  if (!line) throw new Error(`${key} missing from infra/.env: run npm run stack:env`)
  return line.slice(key.length + 1)
}

const REQUEST =
  'Write a short description (about 80 words) of a small library system: who uses it and what they do. ' +
  'Plain text only.\n<request>tạo cho tôi sơ đồ thư viện</request>'

/** The fine-tuned writer's prompt for a request without answers, as ml/prompts/writer_ft.json says to render it. */
function writerFtMessages(request, language) {
  const spec = JSON.parse(readFileSync(path.join(infraDir, '..', '..', 'ml', 'prompts', 'writer_ft.json'), 'utf8'))
  const escaped = request.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
  const lines = [...spec.user.request.map((line) => line.replace('${request}', escaped)), spec.user.last]
  return [
    { role: 'system', content: spec.system.replace('${language}', spec.languages[language]) },
    { role: 'user', content: lines.join(spec.user.join) },
  ]
}

async function chat(model, { thinkingOff = true, maxTokens = 400, messages } = {}) {
  const body = {
    model,
    messages: messages ?? [{ role: 'user', content: REQUEST }],
    temperature: 0,
    max_tokens: maxTokens,
    stream: true,
    cache: { 'no-cache': true },
    ...(thinkingOff ? { reasoning_effort: 'none' } : {}),
  }
  const started = performance.now()
  const response = await fetch(`${base}/v1/chat/completions`, {
    method: 'POST',
    headers: { authorization: `Bearer ${envValue('LITELLM_AI_KEY')}`, 'content-type': 'application/json' },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(300_000),
  })
  // The body of an error may echo the prompt: only the status is shown.
  if (!response.ok) throw new Error(`${model}: LiteLLM answered ${response.status}`)
  let text = ''
  let reasoning = ''
  for (const line of (await response.text()).split('\n')) {
    if (!line.startsWith('data:') || line.includes('[DONE]')) continue
    for (const choice of JSON.parse(line.slice(5)).choices ?? []) {
      text += choice.delta?.content ?? ''
      reasoning += choice.delta?.reasoning_content ?? ''
    }
  }
  return {
    text,
    reasoning,
    seconds: ((performance.now() - started) / 1000).toFixed(1),
    deployment: response.headers.get('x-litellm-model-id'),
    fallbacks: Number(response.headers.get('x-litellm-attempted-fallbacks') ?? 0),
  }
}

const words = (text) => text.split(/\s+/).filter(Boolean).length

async function main() {
  const draft = await chat('uml-writer')
  console.log(
    `1. uml-writer, reasoning_effort none: ${draft.seconds} s, ${words(draft.text)} words, deployment ` +
      `${draft.deployment}, fallbacks ${draft.fallbacks}`,
  )
  console.log(
    draft.text
      .trim()
      .split('\n')
      .map((l) => `   | ${l}`)
      .join('\n'),
  )
  const problems = []
  if (/<\/?think>/.test(draft.text)) problems.push('the answer has a <think> block')
  if (draft.reasoning.trim()) problems.push(`the model reasoned (${draft.reasoning.length} chars): thinking is not off`)
  if (!draft.text.trim()) problems.push('the answer is empty')
  if (draft.deployment !== 'uml-writer-ollama' || draft.fallbacks > 0)
    problems.push('not answered by uml-writer-ollama')

  const thinking = await chat('uml-writer', { thinkingOff: false, maxTokens: 60 })
  console.log(
    `2. uml-writer without reasoning_effort: ${thinking.seconds} s, reasoning ${thinking.reasoning.length} chars, ` +
      `text starts ${JSON.stringify(thinking.text.slice(0, 40))} (informative: thinking shows up as reasoning or ` +
      `as a <think> block, unless the request turns it off)`,
  )

  const fine = await chat('uml-default', { maxTokens: 60 })
  console.log(`3. uml-default: ${fine.seconds} s, deployment ${fine.deployment}, ${fine.text.length} chars`)
  if (fine.deployment !== 'uml-ollama' || !fine.text) problems.push('uml-default did not answer from uml-ollama')

  if (args.includes('--no-writer-ft')) {
    console.log('4. uml-writer-ft: skipped (--no-writer-ft)')
  } else {
    const ft = await chat('uml-writer-ft', {
      maxTokens: 896,
      messages: writerFtMessages('tạo cho tôi sơ đồ thư viện', 'vi'),
    })
    console.log(
      `4. uml-writer-ft, its own prompt, reasoning_effort none: ${ft.seconds} s, ${words(ft.text)} words, ` +
        `deployment ${ft.deployment}, fallbacks ${ft.fallbacks}`,
    )
    console.log(
      ft.text
        .trim()
        .split('\n')
        .slice(0, 8)
        .map((l) => `   | ${l}`)
        .join('\n'),
    )
    if (/<\/?think>/.test(ft.text)) problems.push('uml-writer-ft: the answer has a <think> block')
    if (ft.reasoning.trim()) problems.push('uml-writer-ft reasoned: thinking is not off')
    if (!ft.text.trim()) problems.push('uml-writer-ft: the answer is empty')
    if (ft.deployment !== 'uml-writer-ft-ollama' || ft.fallbacks > 0)
      problems.push('uml-writer-ft was not answered by uml-writer-ft-ollama')
  }

  if (problems.length) throw new Error(`FAIL: ${problems.join('; ')}`)
  console.log('PASS: uml-writer (and uml-writer-ft) answer plain text without thinking, uml-default unaffected')
}

main().catch((error) => {
  console.error(error.message)
  process.exitCode = 1
})

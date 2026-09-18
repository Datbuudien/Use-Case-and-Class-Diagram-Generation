/**
 * How long a change takes to reach the other people in a document (PLAN §9.3, target p95 < 300 ms).
 *
 * One writer sets `loadtest.ping = { seq, sentAt }` every 200 ms; every other client records `now - sentAt` when the
 * value arrives. All clients run in this one process, so there is a single clock and no skew to correct for — what
 * is measured is the round an update really makes: writer → gateway → collaboration server → reader.
 *
 * The platform has to be running (`npm run stack:up`). Each client is a real account that redeemed an editor share
 * link, holds its own collaboration token and its own socket, exactly like one browser tab of that person.
 *
 *   npx tsx load/collab-latency.ts --clients 2,10 --seconds 60
 *   npx tsx load/collab-latency.ts --clients 10 --seconds 30 --config gateway-wifi
 *
 * Results are written to Web/docs/measurements: one file with every sample of a run, and one summary row per run
 * appended to the summary of that day.
 */
import { randomUUID } from 'node:crypto'
import { existsSync } from 'node:fs'
import { appendFile, mkdir, writeFile } from 'node:fs/promises'
import { cpus, release, totalmem, type as osType } from 'node:os'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { HocuspocusProvider } from '@hocuspocus/provider'
import * as Y from 'yjs'

const HERE = dirname(fileURLToPath(import.meta.url))
const MEASUREMENTS = join(HERE, '..', '..', 'docs', 'measurements')
const PASSWORD = 'correct horse battery staple'
const LOAD_MAP = 'loadtest'
const PING_KEY = 'ping'

type Options = {
  gateway: string
  wsUrl: string
  clients: number[]
  seconds: number
  intervalMs: number
  config: string
  singleAccount: boolean
}

type Ping = { seq: number; sentAt: number }
type Sample = { client: number; seq: number; latencyMs: number }
type RunResult = { clients: number; sent: number; samples: Sample[]; startedAt: Date }

/** One clock for every client in this process: sub-millisecond, and the same reading for writer and reader. */
const now = (): number => performance.timeOrigin + performance.now()

const sleep = (ms: number): Promise<void> => new Promise((wake) => setTimeout(wake, ms))

function parseOptions(argv: string[]): Options {
  const value = (name: string, fallback: string): string => {
    const index = argv.indexOf(`--${name}`)
    return index === -1 ? fallback : (argv[index + 1] ?? fallback)
  }
  const gateway = value('gateway', process.env.E2E_GATEWAY_URL ?? 'http://localhost:8080')
  return {
    gateway,
    // The address a browser uses. The collaboration server is deliberately not published to the host, so the only
    // way in from here is the gateway — which is also the path the number should describe.
    wsUrl: value('url', `${gateway.replace(/^http/, 'ws')}/ws/collab`),
    clients: value('clients', '2,10')
      .split(',')
      .map((count) => Number.parseInt(count.trim(), 10))
      .filter((count) => Number.isInteger(count) && count >= 2),
    seconds: Number.parseInt(value('seconds', '60'), 10),
    intervalMs: Number.parseInt(value('interval', '200'), 10),
    config: value('config', 'gateway'),
    singleAccount: argv.includes('--single-account'),
  }
}

type Account = { id: string; accessToken: string }

/** The platform API, with the one retry a client owes a server that answers "slow down". */
async function callApi(
  options: Options,
  path: string,
  init: RequestInit & { accessToken?: string } = {},
): Promise<Response> {
  const { accessToken, ...rest } = init
  for (let attempt = 1; ; attempt++) {
    const response = await fetch(`${options.gateway}/api${path}`, {
      ...rest,
      headers: {
        ...(rest.body === undefined ? {} : { 'Content-Type': 'application/json' }),
        ...(accessToken === undefined ? {} : { Authorization: `Bearer ${accessToken}` }),
        ...rest.headers,
      },
    })
    if (response.status !== 429 || attempt === 5) return response
    // Ten accounts registered from one address look exactly like somebody guessing passwords and are limited the
    // same way. Waiting it out is the honest fix; raising the limit would measure a platform we do not ship.
    const retryAfter = Number(response.headers.get('retry-after') ?? 1)
    await sleep(Math.max(retryAfter, 1) * 1000)
  }
}

async function expectOk(response: Response, what: string): Promise<unknown> {
  if (!response.ok) throw new Error(`${what} answered ${response.status}: ${await response.text()}`)
  return response.status === 204 ? undefined : response.json()
}

async function registerAccount(options: Options, label: string): Promise<Account> {
  const email = `load-${randomUUID()}@uml.local`
  const created = (await expectOk(
    await callApi(options, '/auth/register', {
      method: 'POST',
      body: JSON.stringify({ email, password: PASSWORD, displayName: `Load ${label}` }),
    }),
    'register',
  )) as { id: string }
  const signedIn = (await expectOk(
    await callApi(options, '/auth/login', { method: 'POST', body: JSON.stringify({ email, password: PASSWORD }) }),
    'login',
  )) as { accessToken: string }
  return { id: created.id, accessToken: signedIn.accessToken }
}

async function collabToken(options: Options, account: Account, projectId: string): Promise<string> {
  const minted = (await expectOk(
    await callApi(options, `/projects/${projectId}/collab-token`, { method: 'POST', accessToken: account.accessToken }),
    'collab token',
  )) as { token: string; role: string }
  if (minted.role === 'viewer') throw new Error('a load client was given a read-only ticket')
  return minted.token
}

/** The owner and, unless asked otherwise, one account per client — each a member through an editor share link. */
async function setUpProject(options: Options, clients: number): Promise<{ projectId: string; members: Account[] }> {
  const owner = await registerAccount(options, 'owner')
  const project = (await expectOk(
    await callApi(options, '/projects', {
      method: 'POST',
      body: JSON.stringify({ name: `Đo độ trễ ${clients} client` }),
      accessToken: owner.accessToken,
    }),
    'create project',
  )) as { id: string }

  const members: Account[] = [owner]
  if (!options.singleAccount) {
    const link = (await expectOk(
      await callApi(options, `/projects/${project.id}/share-links`, {
        method: 'POST',
        body: JSON.stringify({ role: 'editor' }),
        accessToken: owner.accessToken,
      }),
      'create share link',
    )) as { token: string }
    for (let index = 1; index < clients; index++) {
      const member = await registerAccount(options, `client ${index}`)
      await expectOk(
        await callApi(options, `/share/${link.token}/redeem`, { method: 'POST', accessToken: member.accessToken }),
        'redeem share link',
      )
      members.push(member)
    }
  }
  return { projectId: project.id, members }
}

type Client = { index: number; doc: Y.Doc; provider: HocuspocusProvider }

async function openClient(options: Options, projectId: string, token: string, index: number): Promise<Client> {
  const doc = new Y.Doc()
  const provider = new HocuspocusProvider({ url: options.wsUrl, name: projectId, token, document: doc })
  await new Promise<void>((ready, failed) => {
    const giveUp = setTimeout(() => failed(new Error(`client ${index} did not sync within 20 s`)), 20_000)
    provider.on('synced', () => {
      clearTimeout(giveUp)
      ready()
    })
    provider.on('authenticationFailed', ({ reason }: { reason: string }) => {
      clearTimeout(giveUp)
      failed(new Error(`client ${index} was refused: ${reason}`))
    })
  })
  return { index, doc, provider }
}

async function measure(options: Options, clients: number): Promise<RunResult> {
  const { projectId, members } = await setUpProject(options, clients)
  const tokens: string[] = []
  for (let index = 0; index < clients; index++) {
    tokens.push(await collabToken(options, members[options.singleAccount ? 0 : index]!, projectId))
  }

  const open: Client[] = []
  const samples: Sample[] = []
  let sent = 0
  const startedAt = new Date()

  try {
    for (let index = 0; index < clients; index++) {
      open.push(await openClient(options, projectId, tokens[index]!, index))
    }

    // Only the readers are timed. The writer's own observer fires inside its own transaction and would measure
    // nothing but the cost of a local Yjs write.
    const [writer, ...readers] = open
    for (const reader of readers) {
      const map = reader.doc.getMap<Ping>(LOAD_MAP)
      map.observe(() => {
        const ping = map.get(PING_KEY)
        if (ping) samples.push({ client: reader.index, seq: ping.seq, latencyMs: now() - ping.sentAt })
      })
    }

    const pings = writer!.doc.getMap<Ping>(LOAD_MAP)
    const until = now() + options.seconds * 1000
    process.stdout.write(`  ${clients} clients for ${options.seconds}s `)
    while (now() < until) {
      sent++
      pings.set(PING_KEY, { seq: sent, sentAt: now() })
      if (sent % 25 === 0) process.stdout.write('.')
      await sleep(options.intervalMs)
    }
    // The last pings are still in the air; they deserve the same chance to arrive as every other one.
    await sleep(1_000)
    process.stdout.write('\n')
  } finally {
    for (const client of open) {
      client.provider.destroy()
      client.doc.destroy()
    }
    // The project existed for this run alone, and its document is now full of pings.
    await callApi(options, `/projects/${projectId}`, {
      method: 'DELETE',
      accessToken: members[0]!.accessToken,
    }).catch(() => undefined)
  }

  return { clients, sent, samples, startedAt }
}

/** Nearest rank: the smallest sample that this share of the samples does not exceed. */
function percentile(sorted: number[], share: number): number {
  if (sorted.length === 0) return Number.NaN
  return sorted[Math.max(1, Math.ceil(share * sorted.length)) - 1]!
}

const round = (value: number): string => (Number.isFinite(value) ? value.toFixed(1) : '')

function summarize(options: Options, run: RunResult) {
  const latencies = run.samples.map((sample) => sample.latencyMs).sort((left, right) => left - right)
  const readers = run.clients - 1
  const expected = run.sent * readers
  return {
    startedAt: run.startedAt.toISOString(),
    config: options.config,
    url: options.wsUrl,
    clients: run.clients,
    readers,
    seconds: options.seconds,
    intervalMs: options.intervalMs,
    accounts: options.singleAccount ? 1 : run.clients,
    sent: run.sent,
    expected,
    received: latencies.length,
    lostPct: expected === 0 ? 0 : ((expected - latencies.length) / expected) * 100,
    p50: percentile(latencies, 0.5),
    p95: percentile(latencies, 0.95),
    p99: percentile(latencies, 0.99),
    max: latencies.at(-1) ?? Number.NaN,
  }
}

type Summary = ReturnType<typeof summarize>

const SUMMARY_HEADER =
  'startedAt,config,url,clients,readers,seconds,intervalMs,accounts,sent,received,lostPct,p50Ms,p95Ms,p99Ms,maxMs,machine\n'

const machine = (): string =>
  `${osType()} ${release()} · Node ${process.versions.node} · ${cpus().length} vCPU · ${Math.round(totalmem() / 2 ** 30)} GB`

/**
 * File names carry the local time of the machine the run happened on, so they line up with what the report says;
 * the exact moment is in the `startedAt` column, in UTC.
 */
function stamp(date: Date): string {
  const pad = (value: number): string => String(value).padStart(2, '0')
  const day = `${date.getFullYear()}${pad(date.getMonth() + 1)}${pad(date.getDate())}`
  return `${day}-${pad(date.getHours())}${pad(date.getMinutes())}${pad(date.getSeconds())}`
}

async function write(options: Options, run: RunResult, summary: Summary): Promise<string> {
  await mkdir(MEASUREMENTS, { recursive: true })

  const rawPath = join(MEASUREMENTS, `collab-latency-${stamp(run.startedAt)}-${options.config}-n${run.clients}.csv`)
  const rows = run.samples.map((sample) => `${sample.client},${sample.seq},${sample.latencyMs.toFixed(2)}`)
  await writeFile(rawPath, ['client,seq,latencyMs', ...rows, ''].join('\n'), 'utf8')

  // One summary per day and configuration: the runs for two and for ten clients belong in the same table.
  const summaryPath = join(
    MEASUREMENTS,
    `collab-latency-${stamp(run.startedAt).slice(0, 8)}-${options.config}-summary.csv`,
  )
  const header = existsSync(summaryPath) ? '' : SUMMARY_HEADER
  const line = [
    summary.startedAt,
    summary.config,
    summary.url,
    summary.clients,
    summary.readers,
    summary.seconds,
    summary.intervalMs,
    summary.accounts,
    summary.sent,
    summary.received,
    summary.lostPct.toFixed(2),
    round(summary.p50),
    round(summary.p95),
    round(summary.p99),
    round(summary.max),
    machine(),
  ].join(',')
  await appendFile(summaryPath, `${header}${line}\n`, 'utf8')
  return rawPath
}

async function main(): Promise<void> {
  const options = parseOptions(process.argv.slice(2))
  if (options.clients.length === 0) throw new Error('--clients takes counts of two or more, for example 2,10')

  const health = await fetch(`${options.gateway}/actuator/health/readiness`).catch(() => null)
  if (!health?.ok) {
    throw new Error(`The gateway is not answering at ${options.gateway}. Start the platform first:\n  npm run stack:up`)
  }

  console.log(`Collaboration latency · ${options.config} · ${options.wsUrl}`)
  for (const clients of options.clients) {
    const run = await measure(options, clients)
    const summary = summarize(options, run)
    const path = await write(options, run, summary)
    console.log(
      `  n=${summary.clients}: p50 ${round(summary.p50)} ms · p95 ${round(summary.p95)} ms` +
        ` · p99 ${round(summary.p99)} ms · max ${round(summary.max)} ms` +
        ` · ${summary.received}/${summary.expected} samples (${summary.lostPct.toFixed(2)}% lost)`,
    )
    console.log(`  → ${path}`)
  }
}

main().then(
  () => process.exit(0),
  (error: unknown) => {
    console.error(error instanceof Error ? error.message : error)
    process.exit(1)
  },
)

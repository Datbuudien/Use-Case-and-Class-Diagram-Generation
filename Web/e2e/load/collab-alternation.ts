/**
 * Which collaboration instance each socket of a load run landed on, read from the instances' own logs.
 *
 * `collab-latency.ts --instances 2` assumes that the sockets of a run alternate between the two instances in the order
 * they were opened. Behind the gateway nothing on the client side can tell, so this asks the servers: every accepted
 * socket is logged as "connection authenticated" with its project, and sorting those lines by time per project gives
 * the order. A run is consistent with the assumption when the sequence alternates strictly.
 *
 *   npx tsx load/collab-alternation.ts --since 2026-10-29T08:00:00Z
 *   npx tsx load/collab-alternation.ts --since 2026-10-29T07:57:30Z --until 2026-10-29T08:00:00Z
 *   npx tsx load/collab-alternation.ts --since 10m --containers uml-collab-collab-1,uml-collab-collab-2-1
 *
 * Exits 1 when a project's sockets did not alternate. Needs the Docker CLI.
 */
import { execFileSync } from 'node:child_process'

type Accepted = { at: string; container: string; projectId: string }

const value = (argv: string[], name: string, fallback: string): string => {
  const index = argv.indexOf(`--${name}`)
  return index === -1 ? fallback : (argv[index + 1] ?? fallback)
}

function accepted(container: string, since: string, until: string | undefined): Accepted[] {
  const window = until === undefined ? ['--since', since] : ['--since', since, '--until', until]
  // "connection authenticated" is an info line, which the service writes to stdout — the only stream returned here.
  const output = execFileSync('docker', ['logs', ...window, container], {
    encoding: 'utf8',
    stdio: ['ignore', 'pipe', 'pipe'],
    maxBuffer: 64 * 2 ** 20,
  })
  const rows: Accepted[] = []
  for (const line of output.split('\n')) {
    if (!line.includes('"connection authenticated"')) continue
    const entry = JSON.parse(line) as { '@timestamp': string; projectId: string }
    rows.push({ at: entry['@timestamp'], container, projectId: entry.projectId })
  }
  return rows
}

function main(): void {
  const argv = process.argv.slice(2)
  const since = value(argv, 'since', '15m')
  const until = argv.includes('--until') ? value(argv, 'until', '') : undefined
  const containers = value(argv, 'containers', 'uml-collab-collab-1,uml-collab-collab-2-1').split(',')

  const byProject = new Map<string, Accepted[]>()
  for (const row of containers.flatMap((container) => accepted(container, since, until))) {
    byProject.set(row.projectId, [...(byProject.get(row.projectId) ?? []), row])
  }

  let consistent = true
  for (const [projectId, rows] of byProject) {
    // ISO timestamps of one clock sort as strings.
    rows.sort((left, right) => left.at.localeCompare(right.at))
    const sequence = rows.map((row) => containers.indexOf(row.container))
    const alternates = sequence.every((instance, index) => index === 0 || instance !== sequence[index - 1])
    consistent &&= alternates
    const counts = containers.map((container) => rows.filter((row) => row.container === container).length)
    console.log(
      `${projectId}  ${rows.length} sockets  writer on ${containers[sequence[0]!]}  per instance ${counts.join('/')}` +
        `  ${alternates ? 'alternating' : 'NOT alternating'}  ${sequence.join('')}`,
    )
  }
  if (byProject.size === 0) console.log(`no accepted sockets since ${since}`)
  process.exit(consistent ? 0 : 1)
}

main()

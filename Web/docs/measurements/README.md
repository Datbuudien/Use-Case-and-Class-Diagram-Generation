# Measurements

Numbers for the report, produced by scripts in this repository and kept here with the configuration they were taken
under. Every file is the raw output of a run — nothing here is typed in by hand.

## Collaboration latency

How long a change takes to reach the other people editing the same project.

```bash
npm run stack:up                                   # the platform has to be running
npm run load:collab -- --clients 2,10 --seconds 60
```

`e2e/load/collab-latency.ts` registers one account per client, joins them all to one project through an editor share
link, and opens one WebSocket per client **through the gateway**, exactly as a browser tab does. One of them writes
`loadtest.ping = { seq, sentAt }` every 200 ms; each of the others records `now − sentAt` the moment the value
arrives. All clients run in one process, so there is a single clock and no skew to correct for. The project is
deleted when the run ends.

Each run writes two files:

| File                                              | Contents                                              |
| ------------------------------------------------- | ----------------------------------------------------- |
| `collab-latency-<local time>-<config>-n<N>.csv`   | every sample: `client,seq,latencyMs`                  |
| `collab-latency-<local day>-<config>-summary.csv` | one row per run, with p50/p95/p99/max and the machine |

File names carry the local time of the machine; the `startedAt` column is the same moment in UTC.

### 2026-09-19 · one machine, everything on loopback

| Clients | Readers | Duration | Samples   | Lost | p50    | p95    | p99    | max    |
| ------- | ------- | -------- | --------- | ---- | ------ | ------ | ------ | ------ |
| 2       | 1       | 60 s     | 290/290   | 0 %  | 3.4 ms | 4.2 ms | 5.2 ms | 5.6 ms |
| 10      | 9       | 60 s     | 2592/2592 | 0 %  | 3.8 ms | 5.1 ms | 5.5 ms | 7.5 ms |

Machine: Windows 11 (10.0.26200), Node 22.13.0, 16 vCPU, 15 GB RAM; the whole stack in Docker Desktop on the same
host. Path measured: writer → gateway (`ws://localhost:8080/ws/collab`) → collaboration server → reader.

**Target (PLAN §9.3): p95 < 300 ms — met, with room to spare (5.1 ms at ten clients).**

What these numbers do and do not say:

- They measure the platform, not the network: client and server are on one host, so the transport cost is loopback
  and a real user over the internet adds their own round trip on top. Read them as the cost the system itself adds.
- Going from two clients to ten moved p95 by about one millisecond, and no update was lost — the fan-out of a
  document is not where this system will run out of room.
- The writer sends five updates a second for a minute. A person typing produces fewer, larger changes; a cursor
  moving produces more, smaller ones, and those travel through awareness rather than the document.
- One collaboration server instance holds every document. Measuring two instances behind Redis needs the sticky
  routing that milestone has not built yet, so there is no row for it.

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
| `collab-latency-<local time>-<config>-n<N>.csv`   | every sample: `client,seq,latencyMs` (+ `instance`)   |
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
- One collaboration server instance holds every document. Two instances sharing Redis were measured later — see
  2026-10-29 below.

### 2026-10-29 · N = 10 and 25, direct and through the gateway, one and two instances

Four configurations, each at 10 and 25 clients for 60 s (one writer at 5 updates/s, every other client timed):

| Config             | Stack                      | Socket path                                                          |
| ------------------ | -------------------------- | -------------------------------------------------------------------- |
| `direct-1x`        | `npm run stack:load`       | `ws://localhost:1234` → collaboration server                         |
| `gateway-1x`       | `npm run stack:load`       | `ws://localhost:8080/ws/collab` → gateway → collaboration server     |
| `direct-2x-redis`  | `npm run stack:load:scale` | client i → instance i mod 2 (`ws://localhost:1234`, `:1244`)         |
| `gateway-2x-redis` | `npm run stack:load:scale` | gateway → round-robin nginx (`collab-lb`) → one of the two instances |

```bash
npm run stack:load
npm run load:collab -- --clients 10,25 --seconds 60 --config direct-1x --url ws://localhost:1234
npm run load:collab -- --clients 10,25 --seconds 60 --config gateway-1x
npm run stack:load:scale
npm run load:collab -- --clients 10,25 --seconds 60 --config direct-2x-redis --url ws://localhost:1234,ws://localhost:1244
npm run load:collab -- --clients 10,25 --seconds 60 --config gateway-2x-redis --instances 2
npx tsx e2e/load/collab-alternation.ts --since <start of the 2x runs>   # which instance each socket landed on
npm run stack:load:down
```

`infra/docker-compose.load.yml` publishes the collaboration port on loopback, for the direct path only;
`infra/docker-compose.scale.yml` adds a second instance, turns on the Hocuspocus Redis extension on both, and puts
`collab-lb` (nginx, one worker, round robin) between the gateway and them. Accounts, tokens and projects always go
through the gateway; only the sockets change path.

| Config             | N   | Samples   | Lost | p50    | p95    | p99     | max     | p50 / p95 writer's instance | p50 / p95 other instance |
| ------------------ | --- | --------- | ---- | ------ | ------ | ------- | ------- | --------------------------- | ------------------------ |
| `direct-1x`        | 10  | 2619/2619 | 0 %  | 3.4 ms | 5.8 ms | 9.9 ms  | 19.8 ms | —                           | —                        |
| `direct-1x`        | 25  | 7008/7008 | 0 %  | 3.7 ms | 6.0 ms | 7.3 ms  | 9.6 ms  | —                           | —                        |
| `gateway-1x`       | 10  | 2619/2619 | 0 %  | 4.1 ms | 5.9 ms | 8.4 ms  | 12.1 ms | —                           | —                        |
| `gateway-1x`       | 25  | 6984/6984 | 0 %  | 4.3 ms | 6.6 ms | 9.5 ms  | 13.5 ms | —                           | —                        |
| `direct-2x-redis`  | 10  | 2619/2619 | 0 %  | 4.5 ms | 7.7 ms | 10.2 ms | 13.4 ms | 3.0 / 5.0 ms                | 5.2 / 8.4 ms             |
| `direct-2x-redis`  | 25  | 7008/7008 | 0 %  | 4.5 ms | 7.4 ms | 9.2 ms  | 10.7 ms | 3.2 / 4.8 ms                | 5.5 / 8.1 ms             |
| `gateway-2x-redis` | 10  | 2619/2619 | 0 %  | 4.6 ms | 6.6 ms | 8.1 ms  | 11.5 ms | 3.5 / 4.8 ms                | 5.2 / 7.2 ms             |
| `gateway-2x-redis` | 25  | 6984/6984 | 0 %  | 4.9 ms | 7.7 ms | 10.6 ms | 13.7 ms | 3.8 / 5.4 ms                | 6.0 / 8.5 ms             |

Machine: the same as 2026-09-19 (Windows 11 10.0.26200, Node 22.13.0, 16 vCPU, 15 GB RAM, whole stack in Docker
Desktop on the host). Writer sends 291–292 updates per run; samples = updates × readers.

**Target (PLAN §9.3): p95 < 300 ms — met in every configuration; the highest p95 is 7.7 ms.**

Reading:

- **The gateway** adds about 0.6 ms at p50 with one instance (3.4 → 4.1 ms at 10 clients, 3.7 → 4.3 ms at 25) and
  under 1 ms at p95. It is one more WebSocket hop on loopback.
- **Going from 10 to 25 clients** moves p95 by at most 1.1 ms in any configuration, and no update was lost: fanning
  one update out to 24 readers is not where the system runs out of room.
- **Two instances** cost the readers on the other instance about 2 ms at p50 and 3 ms at p95 (the update goes
  instance → Redis pub/sub → instance), while readers on the writer's instance are as fast as with one instance. Every
  update still reached every reader on both instances.
- **Socket placement was checked, not assumed.** `collab-latency-20261029-instances.txt` is the output of
  `collab-alternation.ts`: in all four 2x runs the sockets alternated strictly between the instances (5/5 and 13/12),
  with the writer on `collab`. In the gateway runs the client cannot see the instance, so the split into "writer's
  instance" and "other instance" relies on this check. A first gateway-2x attempt was discarded because nginx's health
  check went through the balancer and advanced the rotation between sockets; the balancer now answers its health check
  itself.
- 60 s per run and one run per cell: the max column is one sample and moves between runs (19.8 ms at
  `direct-1x` n=10 is a single outlier; its p99 is 9.9 ms).

What the 2x configuration is **not**: a deployment. Only the realtime path was scaled. The AI apply, snapshots and
the disconnect call (`/internal/docs/{id}/disconnect`, used when a member loses access) still go to `collab` alone,
so a removed member whose socket is on `collab-2` would stay connected; the `collab.project-deleted` queue is shared,
so only one instance hears about a deleted project. Neither path was exercised by these runs.

Files: `collab-latency-20261029-<time>-<config>-n{10,25}.csv` (8 runs, columns `client,seq,latencyMs,instance`;
instance 0 is the writer's), `collab-latency-20261029-<config>-summary.csv` (4 files),
`collab-latency-20261029-instances.txt`.

## AI job latency

How long a whole AI job takes for a user — generate both diagrams, or one edit — and each model call inside it, with
the real model behind LiteLLM.

```bash
npm run stack:up                                     # the platform
npm run model:url -- https://<tunnel>.trycloudflare.com                      # 8B fine-tuned (default model)
npm run load:ai -- --label uml-qwen3-8b-v1.1 --config kaggle-t4
npm run model:url -- https://<tunnel>.trycloudflare.com --model qwen3:4b    # 4B base, latency comparison only
npm run load:ai -- --label qwen3-4b --config kaggle-t4
```

`e2e/load/ai-latency.ts` registers an account and, for each of the 11 sample requirement texts of
`ml/schema/samples` (all different, so LiteLLM's cache never answers), generates both diagrams into a new project
through the gateway, then asks for one edit of the use case diagram. The figures are not timed by the script: a queue
bound to the `uml.events` exchange collects the `ai.job.*` events (job duration, from creation to the end of the
apply) and the `usage.recorded` events (one per model call: latency, tokens, model that answered, fallback, cache hit)
of that account. Cache hits are counted but left out of the latency figures.

Each run writes:

| File                                 | Contents                                                                                |
| ------------------------------------ | --------------------------------------------------------------------------------------- |
| `<day>-ai-latency-<label>-calls.csv` | one row per model call                                                                  |
| `<day>-ai-latency-<label>-jobs.csv`  | one row per job                                                                         |
| `<day>-ai-latency-summary.csv`       | one row per label and task: job p50/p95, call p50/p95, tokens/s, repair rate, fallbacks |

The 4B model is the base `qwen3:4b`, not fine-tuned: the comparison is about speed on the same GPU, not about the
quality of the diagrams (see `ml/eval/reports/ft-v1.md` for quality).

### Results

**2026-10-19 — fine-tuned 8B (`uml-qwen3-8b:v1.1`), config `kaggle-t4-tunnel`**: Ollama 0.40.6 on one Kaggle T4
(model fully in VRAM) reached through a Cloudflare quick tunnel; the stack (gateway, ai, litellm, collab…) on the
laptop in Docker; LiteLLM response cache cleared before the run; jobs one after another.

| Task                        | Jobs | Succeeded | Job p50 | Job p95 | Call p50 | Call p95 | Output tokens/s | Repair rate |
| --------------------------- | ---- | --------- | ------- | ------- | -------- | -------- | --------------- | ----------- |
| Generate (use case + class) | 11   | 9         | 82.8 s  | 177.6 s | 41.5 s   | 82.7 s   | 24.3            | 0.27        |
| Edit (use case)             | 9    | 9         | 29.4 s  | 49.6 s  | 29.2 s   | 49.5 s   | 22.3            | 0           |

- The 2 failed generations are `lint-unrecoverable` on the use case diagram (`orphan-usecase`: a use case reached by no
  actor), still present after 2 repair rounds. In one of them the model returned the identical diagram in all three
  attempts (KI note: stop repeating repairs whose answer does not change).
- A first attempt of this run, without streaming, lost class calls to the tunnel: Cloudflare quick tunnels answer
  HTTP 524 after 100 s without bytes. The AI service now streams from LiteLLM, so long answers keep the connection busy.
- No call fell back to Gemini (no key configured); 1 cache hit was excluded from the latency figures.
- The 4B base comparison has not been run.

Files: `2026-10-19-ai-latency-uml-qwen3-8b-v1.1-calls.csv`, `-jobs.csv`, `2026-10-19-ai-latency-summary.csv`.

**2026-10-22 — v1 (`uml-qwen3-8b:v1.1`) vs v3 (`uml-qwen3-8b:v1.2`), config `kaggle-t4-tunnel`**: Ollama 0.40.8 on
one Kaggle T4 serving both GGUFs (one resident at a time), the same stack, one model after the other; LiteLLM's Redis
cache purged and its container recreated before each run (it also caches in memory). Run after the fix of the step
outcome column (migration 0007), so jobs with only mild lint warnings succeed instead of failing.

| Model | Task     | Jobs | Succeeded | Job p50 | Job p95 | Call p50 | Call p95 | Output tokens/s | Repair rate |
| ----- | -------- | ---- | --------- | ------- | ------- | -------- | -------- | --------------- | ----------- |
| v1    | Generate | 11   | 10        | 82.2 s  | 293.8 s | 40.5 s   | 87.6 s   | 26.7            | 0.27        |
| v1    | Edit     | 10   | 10        | 34.5 s  | 69.6 s  | 27.8 s   | 43.0 s   | 25.0            | 0.20        |
| v3    | Generate | 11   | 11        | 113.8 s | 272.6 s | 42.5 s   | 95.0 s   | 26.5            | 0.64        |
| v3    | Edit     | 11   | 11        | 36.2 s  | 73.5 s  | 28.8 s   | 47.2 s   | 25.7            | 0.45        |

- v1's failed generation is `too-large` (sample_007: 25 use cases, the limit is 20).
- v3 needs more repair rounds: its GGUF sometimes writes malformed keys (`"return:Type"`), which fail the schema.
- One v3 edit repair was answered from the cache (an identical request made earlier in the same run); it is
  counted in the table. Model decision: `ml/eval/reports/w8-model-decision.md`.

Files: `2026-10-22-ai-latency-uml-qwen3-8b-v1.1-w8-{calls,jobs}.csv`, `...-v1.2-w8-{calls,jobs}.csv`,
`2026-10-22-ai-latency-summary.csv` (two earlier v1 runs of that day were discarded: one before the column fix, one
answered from the cache).

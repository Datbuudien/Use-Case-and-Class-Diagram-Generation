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

When these runs were taken, only the realtime path was scaled: the AI apply, snapshots and the disconnect call
(`/internal/docs/{id}/disconnect`, used when a member loses access) went to `collab` alone, so a removed member whose
socket was on `collab-2` stayed connected, and the shared `collab.project-deleted` queue reached only one instance.
Both were fixed afterwards (2026-10-29): a disconnect is passed on to the other instances through Redis, every
instance binds a queue of its own for `project.deleted` besides the shared durable one, and the internal API goes
through `collab-lb` as well. `services/collab/test/scale-out.test.ts` checks the three paths on two instances with a
real Redis and RabbitMQ; the latency numbers above are unaffected (none of these paths is on the update path) and
were not re-measured.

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

## AI queue: waiting vs model time

What five people asking for a diagram at the same moment experience: of the time a generate takes, how much is
waiting for a worker and how much is the model answering.

```bash
npm run stack:up
npm run model:url -- https://<tunnel>.trycloudflare.com
docker exec uml-collab-redis-1 sh -c 'redis-cli --scan --pattern "litellm.cache:*" | xargs -r redis-cli del'
docker compose -f infra/docker-compose.yml --env-file infra/.env up -d --wait --force-recreate litellm
npm run load:ai-queue -- --label uml-qwen3-8b-v1.1 --config kaggle-t4-tunnel --workers 1
```

`e2e/load/ai-queue.ts` registers five accounts, each with its own project (the AI service runs one job per project
at a time), then sends one generate per account at the same moment through the gateway. Each request carries a
different sample requirement text from `ml/schema/samples` (`sample_001`–`sample_005`), so the cache cannot answer
one request with the result of another; any cache hit makes the script exit with code 2. The script does not time
anything itself. Every figure comes from the AI service:

| Column  | Source                                                                         | Meaning                                         |
| ------- | ------------------------------------------------------------------------------ | ----------------------------------------------- |
| `queue` | job `startedAt − createdAt` (`GET /api/ai/jobs/{id}`)                          | waiting for a free worker                       |
| `model` | sum of `latencyMs` of the job's `usage.recorded` events, every attempt         | LiteLLM → Ollama, including repair calls        |
| `other` | `finishedAt − startedAt − model`                                               | prompt, parsing, schema + lint, snapshot, apply |
| `total` | `finishedAt − createdAt`, equal to `durationMs` of `ai.job.succeeded`/`failed` | what the user waits                             |

The end of each job is read from the `ai.job.*` events on `uml.events`, not from the progress stream, so a job that
waits several minutes in the queue does not hold an HTTP stream open. The worker count (`AI_WORKER_CONCURRENCY`,
default 1) cannot be seen from outside: `--workers` only labels the run, and `mostRunningAtOnce` is measured from the
jobs' start and end times.

Each run writes:

| File                                  | Contents                                                                      |
| ------------------------------------- | ----------------------------------------------------------------------------- |
| `<day>-ai-queue-<label>-n5-jobs.csv`  | one row per job, in the order the workers took them                           |
| `<day>-ai-queue-<label>-n5-calls.csv` | one row per model call (step, attempt, outcome, tokens, latency)              |
| `<day>-ai-queue-summary.csv`          | one row per run: queue/model/total p50 and max, queue share, model busy share |

`queueShare` is total queue time ÷ total time over all jobs. `modelBusyShare` is total model time ÷ the time from
the first request to the last result, so 1 means the model was never idle.

### 2026-10-29 · mock model, 5 s per call (mechanics baseline)

`npm run stack:e2e`: the deterministic mock behind LiteLLM, told to wait 5 s per call (`[mock:slow]` appended to each
prompt with `--suffix`), 1 worker, LiteLLM cache purged. A generate is two calls (use case, class), so about 10 s of
"model" per job. This isolates the platform's own share from the model's.

| Order | Queue  | Model  | Other  | Total  |
| ----- | ------ | ------ | ------ | ------ |
| 1     | 0.0 s  | 10.3 s | 0.24 s | 10.6 s |
| 2     | 10.6 s | 10.1 s | 0.20 s | 20.9 s |
| 3     | 20.9 s | 10.1 s | 0.16 s | 31.2 s |
| 4     | 31.2 s | 10.1 s | 0.14 s | 41.4 s |
| 5     | 41.4 s | 10.1 s | 0.14 s | 51.6 s |

- With one worker the jobs run strictly one after another (`mostRunningAtOnce` = 1): job k waits the full run time
  of the k − 1 before it. Queue p50 is 20.9 s and max 41.4 s, against 10.1 s of model per job: two thirds of what
  the five users waited together (`queueShare` 0.67) was queue.
- The platform itself costs 0.14–0.24 s per job (prompt, validation, snapshot, apply), and the model was busy 98 % of
  the run: the queue is the model's time, passed on in turn, not overhead.
- The five requests were created within 8 ms of each other. The order the worker took them is not the order they were
  sent (the POSTs race), so `startOrder` and `slot` are both kept in the CSV.

Files: `2026-10-29-ai-queue-mock-n5-{jobs,calls}.csv`, row `mock` of `2026-10-29-ai-queue-summary.csv`.

### 2026-10-29 · fine-tuned 8B (`uml-qwen3-8b:v1.1`), 1 worker, config `kaggle-t4-tunnel`

Ollama 0.40.13 on one Kaggle T4 (Q4_K_M, model fully in VRAM, loaded before the run so no job pays for loading it),
reached through a Cloudflare quick tunnel; the rest of the stack on the laptop in Docker with the default
`AI_WORKER_CONCURRENCY=1`; LiteLLM's Redis cache purged and its container recreated before the run. The five
generates were sent at 08:51:40 UTC.

| Order | Sample       | Queue   | Model   | Other  | Total   | Calls | Repair rounds |
| ----- | ------------ | ------- | ------- | ------ | ------- | ----- | ------------- |
| 1     | `sample_001` | 0.2 s   | 60.6 s  | 0.64 s | 61.5 s  | 2     | 0             |
| 2     | `sample_005` | 61.5 s  | 154.9 s | 0.34 s | 216.7 s | 3     | 1 (class)     |
| 3     | `sample_004` | 216.7 s | 68.1 s  | 0.15 s | 284.9 s | 3     | 1 (use case)  |
| 4     | `sample_003` | 285.0 s | 98.4 s  | 0.18 s | 383.5 s | 2     | 0             |
| 5     | `sample_002` | 383.5 s | 65.4 s  | 0.11 s | 449.1 s | 2     | 0             |

| Queue p50 | Queue max | Model p50 | Model max | Total p50 | Total max | Queue share | Model busy | Output tokens/s |
| --------- | --------- | --------- | --------- | --------- | --------- | ----------- | ---------- | --------------- |
| 216.7 s   | 383.5 s   | 68.1 s    | 154.9 s   | 284.9 s   | 449.1 s   | 0.68        | 1.00       | 29.2            |

All 5 succeeded; 12 model calls, none from the cache, no fallback.

Reading:

- **The queue costs more than the model.** The median user waited 216.7 s for a worker and 68.1 s for the model;
  over all five, 68 % of the waiting was queue. The last user waited 6.4 minutes before their job started, for 65 s
  of model work. This is the same proportion as the mock baseline (0.67): it follows from one worker and five equal
  requests, not from this model.
- **The model is the bottleneck, not the platform.** The model was answering someone for 100 % of the 7.5-minute
  run, and the platform's own share was 0.11–0.64 s per job. Each job's queue time is the sum of the run times of the
  jobs before it.
- **One slow job holds up everyone behind it.** Job 2 needed a class repair round (three calls, 154.9 s) and alone
  pushed the three later users back by 2.5 minutes. With one worker, the order of the requests matters as much as
  their size.
- **More workers would not shorten this run on this machine.** Speeding it up needs more model throughput (a second
  GPU or Ollama instance, a faster or smaller model), not more workers on the AI service. This is reasoning, not a
  measured result. With `AI_WORKER_CONCURRENCY` > 1 against a single Ollama, the waiting would move from the queue
  into `model` (Ollama queues or shares the GPU itself), and the total would stay set by the GPU's throughput; that
  configuration was not measured. Even so, the median generate on its own (61–98 s here, 82 s on 2026-10-22) is
  already over a minute.
- Model time per job matches the sequential runs of 2026-10-19/22 (call speed 29.2 output tokens/s here, against
  24–27 then). Being queued does not slow a job down once it runs.
- One run of five on one laptop and one T4, through a tunnel: the order and the repair rounds are what they happened
  to be, and a different set of five texts would move the numbers. The structure (queue ≈ the run time of everything
  before you) does not depend on that.

Files: `2026-10-29-ai-queue-uml-qwen3-8b-v1.1-n5-{jobs,calls}.csv`, row `uml-qwen3-8b-v1.1` of
`2026-10-29-ai-queue-summary.csv`.

## Models on one Kaggle server: fine-tuned + requirements writers

From W14 a short request ("tạo cho tôi sơ đồ thư viện") first goes to a **requirements writer**, which drafts a full
requirements text before the fine-tuned model turns it into diagrams: the base `qwen3:8b`, not fine-tuned (it also asks
the clarifying questions and splits edit messages), or, from W15.4, the **fine-tuned writer** `uml-writer-qwen3-4b:v1`
(Qwen3-4B trained on `writer-v1.0.0`, W15.3), chosen by `AI_WRITER_PROMPT=writer-ft-1.0`. All run on one Ollama server
in `ml/serve/kaggle_serve_ollama.ipynb`, behind one tunnel:

| Ollama model             | GPU   | LiteLLM alias   | `model_info.id`        | `infra/.env`          |
| ------------------------ | ----- | --------------- | ---------------------- | --------------------- |
| `uml-qwen3-8b:v1.1`      | T4 #1 | `uml-default`   | `uml-ollama`           | `UML_LITELLM_MODEL`   |
| `qwen3:8b`               | T4 #2 | `uml-writer`    | `uml-writer-ollama`    | `UML_WRITER_MODEL`    |
| `uml-writer-qwen3-4b:v1` | T4 #2 | `uml-writer-ft` | `uml-writer-ft-ollama` | `UML_WRITER_FT_MODEL` |

`uml-default` and `uml-writer` fall back to `uml-fallback` (Gemini), which only answers when `GEMINI_API_KEY` is set;
`uml-writer-ft` has no fallback (its prompt only works with its own model). Thinking is off per request for all three
(`"reasoning_effort": "none"`, which LiteLLM sends to Ollama as `think: false`). The AI service checks the SHA-256 of
`ml/prompts/writer_ft.json` at start-up when it serves the fine-tuned writer, and refuses to start on any other bytes.

### Steps

On Kaggle (notebook `kaggle_serve_ollama.ipynb`; inputs: the diagram model's training output **and** the output of
`kaggle_train_writer_v1`, which holds `uml-writer-qwen3-4b-v1-q4_k_m.gguf` and its `Modelfile`):

1. Settings → Accelerator **GPU T4 x2**, Internet **On**; Add Input → the two notebook outputs (pick the versions whose
   Output holds the GGUF files).
2. **Run All** and keep the tab open. The create/pull cell prints its progress every 15 s (about 5 GB for each 8B
   model, 2.5 GB for the writer); the warm-up lines must show the diagram model alone on one GPU, both writers on the
   other, every model 100 % in VRAM and an `OK:` line, no warning:
   ```
   warm-up uml-qwen3-8b:v1.1: '{}' in …s; GPU memory +MiB {0: …, 1: 0}
   warm-up qwen3:8b: '{}' in …s; GPU memory +MiB {0: 0, 1: …}
   warm-up uml-writer-qwen3-4b:v1: '…' in …s; GPU memory +MiB {0: 0, 1: …}
   GPU 0 holds uml-qwen3-8b:v1.1
   GPU 1 holds qwen3:8b
   GPU 1 holds uml-writer-qwen3-4b:v1
   OK: uml-qwen3-8b:v1.1 alone on GPU 0, qwen3:8b and uml-writer-qwen3-4b:v1 on GPU 1, all fully in VRAM
   ```
   Without the writer's input the notebook serves the first two models and prints a warning (then pass
   `--no-writer-ft` to `model:url` and `smoke-writer.mjs`).
3. The tunnel cell prints `PUBLIC OLLAMA URL: https://<random>.trycloudflare.com`.

On the laptop, in `Web/`:

```bash
npm run stack:up                                                   # adds UML_WRITER_*_MODEL to infra/.env if missing
npm run model:url -- https://<random>.trycloudflare.com            # checks the three models, writes the four settings,
                                                                   # recreates litellm
docker compose -f infra/docker-compose.yml --env-file infra/.env run --rm litellm-keys   # once: lets the AI key call the new aliases
node infra/scripts/smoke-writer.mjs                                # raw chat calls through LiteLLM
```

`model:url` fails when a model is missing from the tunnel (`--writer-model` / `--writer-ft-model` name other tags,
`--no-writer-ft` skips the fine-tuned writer); with `--local` a missing writer only warns, since a 6 GB laptop GPU
cannot hold them all. `litellm-keys` also runs on every `stack:up`; it adds `uml-writer` and `uml-writer-ft` to the AI
service's key when the key was created before the aliases existed.

`smoke-writer.mjs` calls LiteLLM with the AI service's key, streamed and with the cache bypassed: (1) `uml-writer`
with `reasoning_effort: "none"` must answer plain text with no `<think>` tag **and no reasoning**, from
`uml-writer-ollama` without fallback; (2) the same call without `reasoning_effort`, informative only; (3) one call to
`uml-default`; (4) `uml-writer-ft` with the fine-tuned writer's own prompt (rendered from `writer_ft.json` as in
training): plain text, no thinking, from `uml-writer-ft-ollama`. LiteLLM takes a `<think>…</think>` block out of the
text: non-streamed it moves into
`reasoning_content`, streamed only the tags go and the thinking stays in the text. A missing `<think>` tag therefore
proves nothing; what proves thinking is off is the request flag, and an empty reasoning field.

Turn the Kaggle session off when done (power button). Kaggle counts GPU quota by session time, the same for T4 x2 as
for one GPU, so the second and third models cost no extra quota.

### Results

**2026-11-30 — e2e stack, mock model** (`npm run stack:e2e` services `postgres redis mock-llm litellm`, LiteLLM
`main-v1.83.14-stable`): checks the wiring, not a GPU.

```
1. uml-writer, reasoning_effort none: 0.1 s, 331 words, deployment uml-writer-ollama, fallbacks 0
2. uml-writer without reasoning_effort: 0.0 s, reasoning 0 chars, text starts "\nOkay, the user wants a system descripti"
3. uml-default: 0.0 s, deployment uml-ollama, 2399 chars
PASS: uml-writer answers plain text without thinking, uml-default unaffected
```

Line 2 is the mock's stand-in for thinking: without the flag it answers with a `<think>` block, and the streamed
answer arrives with the tags removed and the thinking left in the text.

**Kaggle T4 x2, real models**: not run yet. Paste the warm-up lines of the notebook and the output of
`smoke-writer.mjs` here, with the date and the Ollama version the notebook prints.

## Short requests: direct vs writer (A) vs clarify + writer (A+B)

Does rewriting a short request into full requirements before generation help the fine-tuned model? Twenty requests
of 4–20 words (10 vi, 10 en, domains outside the dataset), each generated three ways: the request as it is
(`direct`), the writer's draft accepted unchanged (`writer`, A), and the draft written after the writer's questions
were answered from a fixed sheet (`clarify-writer`, A+B). Everything — requests, answer sheets, the answer rule,
metrics and the wording of the conclusions — was fixed before any run in
[`2026-11-30-short-requests-protocol.md`](2026-11-30-short-requests-protocol.md); the domains are checked in
[`2026-11-30-short-requests-novelty.md`](2026-11-30-short-requests-novelty.md) (dataset not in git, so the report is the
record). The scripts are in `e2e/eval/short-requests/`.

### Steps

Kaggle: the server of § "Models on one Kaggle server" above (GPU T4 x2, the diagram model and the writer on different
GPUs; the fine-tuned writer is not needed here — without its input, add `--no-writer-ft` to `model:url` and
`smoke-writer.mjs`). Then, in `Web/`:

```bash
docker compose -f infra/docker-compose.yml --env-file infra/.env build ai     # an image with writer-1.1 (stack:up does not rebuild)
npm run stack:up
npm run model:url -- https://<random>.trycloudflare.com
node infra/scripts/smoke-writer.mjs                               # must PASS before the run
npm run eval:short -w e2e -- --label uml-qwen3-8b-v1.1 --config kaggle-t4x2-tunnel
npm run eval:short:summary -w e2e -- --label uml-qwen3-8b-v1.1 --day <day the run started>
```

The writer is `writer-1.1` with its self-check (protocol change note). Since 2026-12-05 it is no longer the AI
service's default (the fine-tuned writer is), so `run.ts` recreates the AI service with `AI_WRITER_PROMPT=writer-1.1`
and `AI_WRITER_CHECK=true` before the first arm, stops if a draft reports another prompt version, and restores the
defaults at the end; the writer CSV records the prompt version and the check of every draft. The run takes about two hours (60 generations plus 40 writer calls and up to 40 self-checks, one at a
time). It purges LiteLLM's cache before
each arm (the Redis keys and a recreated container), raises the run account's daily token limit, and appends every
finished run to the CSVs, so after a dropped tunnel the same command with `--day <same day>` continues where it
stopped (restart the notebook, `model:url` again first). A run that fails for the infrastructure is repeated once on
its own. Exit code 2 means a model call came from the cache: the arms are then not independent — purge and run
the affected arm again under a new label.

Optional blinded rating (protocol §8): `npm run eval:short:blind -w e2e -- --label … --day …` builds
`<day>-short-requests-<label>-blind/` (give only this folder to the rater; the key stays beside it); after the sheet
is filled, `npm run eval:short:score -w e2e -- --label … --day …`.

| File                                      | Contents                                                                                            |
| ----------------------------------------- | --------------------------------------------------------------------------------------------------- |
| `<day>-short-requests-<label>-jobs.csv`   | one row per request and arm: outcome, first-attempt checks, repair rounds, element counts, times    |
| `<day>-short-requests-<label>-writer.csv` | questions, the answers sent, the draft text, writer times and tokens                                |
| `<day>-short-requests-<label>-calls.csv`  | every model call (writer and fine-tuned): step, attempt, outcome, model, cache hit, tokens, latency |
| `<day>-short-requests-<label>-diagrams/`  | PlantUML of every generated diagram                                                                 |
| `<day>-short-requests-<label>-summary.*`  | per-arm table and paired comparisons; every number of the results below                             |

The pipeline was checked end to end on the e2e stack with the mock models (3 requests × 3 arms, resumed after an
interruption, summary, blind sheet and scoring) on 2026-11-30; those mock outputs are not kept, they carry no
information about the models.

### Results

**Kaggle T4 x2, real models**: not run yet. Paste the per-arm table and the paired comparisons of
`<day>-short-requests-<label>-summary.md` here, with the date, the Ollama version and any deviation from the protocol.

## Writer dev set: writer-1.0 vs writer-1.1 (+ self-check)

A development check of the writer's prompt change, before the short-request run uses it: ten new short requests
(5 vi, 5 en, domains outside the dataset and outside the 20 short requests), each drafted by `writer-1.0` and by
`writer-1.1` with its self-check, then generated by the fine-tuned model; two word-level counts per run — near-duplicate
use case pairs, and draft rules that need a person without that person's action. Protocol, counts and steps (fixed
before any run): [`2026-12-02-writer-1.1-dev.md`](2026-12-02-writer-1.1-dev.md); domains checked in
[`2026-12-02-writer-dev-novelty.md`](2026-12-02-writer-dev-novelty.md). Scripts in `e2e/eval/writer-dev/`; the summary
table goes into § 6 of the protocol. About an hour on the Kaggle T4 x2 server.

### Results

**2026-12-02 — e2e stack, mock models** (dry run of `run.ts` + `summarize.ts --no-write`, 10 requests × 2 versions):
the pipeline works end to end (AI service recreated per version, `done.promptVersion` checked, 20 drafts, 20 jobs
succeeded, both counts 0 on the mock's fixed texts). Self-check cost on the mock: draft wall time median 68.5 ms with
`writer-1.0` and 95.5 ms with `writer-1.1` (+27 ms); the `draft_check` call itself 25 ms median (22–44 ms, n = 10, all
`unchanged`, none from the cache). That is LiteLLM and service overhead only; with the real model the check generates
a whole draft again, so expect it to take about as long as the draft. The mock outputs are not kept.

**Kaggle T4 x2, real models**: not run yet — `summarize.ts` writes the table into § 6 of the protocol.

## Writer comparison: direct vs writer-1.1 vs fine-tuned writer (W15.4)

Which writer gives the fine-tuned diagram model the better input? 44 very short requests (7–13 words), one per use
case source of the test split of `uml-v1.1.0`, written by the W15.3 teacher procedure and frozen; three arms —
`direct` (the request as it is), `writer-1.1` (the prompt writer with its self-check, on `qwen3:8b`) and `writer-ft`
(the fine-tuned Qwen3-4B writer) — each followed by a generate job with the fine-tuned model, no clarifying step, no
review. The written diagrams are scored against the gold diagrams of each source with `uml_eval.metrics.score_ir`
(primary: use case F1), plus validity, repair rounds, near-duplicate use cases, writer time and tokens; paired per
input, exact sign test, wording fixed in advance. Protocol (fixed before any run):
[`2026-12-03-writer-ft-protocol.md`](2026-12-03-writer-ft-protocol.md). Scripts: `e2e/eval/writer-ft/` (run, summary)
and `ml/eval/uml_eval/writer_ft_eval.py` (gold scores); inputs written by `ml/eval/uml_eval/writer_ft_inputs.py`.

### Steps

The fine-tuned writer must exist first: `ml/finetune/kaggle_train_writer_v1.ipynb` run to the end (its output holds
`uml-writer-qwen3-4b-v1-q4_k_m.gguf`, `Modelfile` and `gguf.json`; `ml/finetune/runs/writer-v1/summarize.py` read).

On Kaggle: `ml/serve/kaggle_serve_ollama.ipynb` with **both** training outputs as inputs, GPU T4 x2, Internet On,
**Run All** (§ "Models on one Kaggle server": the `OK:` line, three models in VRAM), keep the tab open, copy the URL.
Then, in `Web/`:

```bash
docker compose -f infra/docker-compose.yml --env-file infra/.env build ai      # the image with writer-ft (stack:up does not rebuild)
npm run stack:up                                                                # also adds uml-writer-ft to the AI key
docker compose -f infra/docker-compose.yml --env-file infra/.env logs ai | grep "AI service ready"   # … prompt writer-1.1 …
npm run model:url -- https://<random>.trycloudflare.com                         # checks the three models
node infra/scripts/smoke-writer.mjs                                             # 4 steps, must PASS
npm run eval:writer-ft -w e2e -- --label uml-qwen3-8b-v1.1 --config kaggle-t4x2-tunnel
cd ../ml/eval && py -m uml_eval.writer_ft_eval score --label uml-qwen3-8b-v1.1 --day <day the run started>
cd ../../Web && npm run eval:writer-ft:summary -w e2e -- --label uml-qwen3-8b-v1.1 --day <day the run started>
```

The run recreates the AI service per arm (`AI_WRITER_PROMPT=writer-1.1` + check, then `writer-ft-1.0`) and back to
its defaults at the end, purges LiteLLM's cache before each arm, raises the run account's token limit and appends every
finished run to the CSVs: after a dropped tunnel, restart the notebook, `model:url` again, and the same command with
`--day <same day>` continues. It stops when a draft reports another prompt version or a writer call another alias (a
service that was not recreated, a key without `uml-writer-ft`). Expect about 3–4 hours (132 generations at about
80 s, 44 drafts + 44 self-checks on `qwen3:8b`, 44 drafts on the 4B writer). Exit code 2 means a model call came from
the cache: purge and run the affected arm again under a new label.

| File                                         | Contents                                                                                        |
| -------------------------------------------- | ----------------------------------------------------------------------------------------------- |
| `<day>-writer-ft-<label>-jobs.csv`           | one row per input and arm: outcome, first-attempt checks, repair rounds, counts, writer, times  |
| `<day>-writer-ft-<label>-calls.csv`          | every model call: step, attempt, outcome, alias, model, cache hit, fallback, tokens, latency    |
| `<day>-writer-ft-<label>-scores.csv`         | gold F1 values per run (use cases, actors, use case relations, classes, attributes, class rel.) |
| `<day>-writer-ft-<label>-summary.*`          | per-arm table, by language and slice, paired comparisons; every number of the results below     |
| `ml/eval/runs/writer-ft/<day>-<label>/` (\*) | `drafts.jsonl`, `ir.jsonl` (final IR per job), `diagrams/` (PlantUML)                           |

(\*) Git-ignored: model outputs on test-split inputs stay off GitHub (owner decision of 2026-10-20); the CSVs hold
numbers only.

### Results

**2026-12-05 — Kaggle T4 x2 (served from the notebook's interactive session), Ollama 0.40.21, `uml-qwen3-8b:v1.1`, `qwen3:8b`, `uml-writer-qwen3-4b:v1` (GGUF sha256 `4dea01128043ef5f287c484514cd77414500e06f03bcbba2fa645a48fe3f492d`, the adapter of epoch 1), cloudflared 2026.12.0; 132 runs from 11:09 to 14:53 (UTC+7), 422 model calls, no cache hit, no fallback, no infrastructure retry.** Numbers copied from [`2026-12-05-writer-ft-uml-qwen3-8b-v1.1-summary.md`](2026-12-05-writer-ft-uml-qwen3-8b-v1.1-summary.md) (from `-jobs.csv` and `-scores.csv`):

| Metric (per arm, 44 inputs)               | direct | writer-1.1 | writer-ft |
| ----------------------------------------- | -----: | ---------: | --------: |
| Jobs succeeded                            |     37 |         42 |        40 |
| Schema-valid first answer (both diagrams) |     34 |         40 |        41 |
| Lint-clean without repair (both diagrams) |     29 |         37 |        40 |
| Repair rounds, total                      |     10 |          6 |         3 |
| **Use case F1 (primary)**, mean           |  0.118 |      0.109 |     0.187 |
| Use case F1, median                       |  0.043 |      0.106 |     0.148 |
| Use case F1, micro                        |  0.119 |      0.124 |     0.195 |
| Actor F1, mean                            |  0.299 |      0.281 |     0.287 |
| Class F1, mean                            |  0.213 |      0.237 |     0.228 |
| Attribute F1, mean                        |  0.120 |      0.123 |     0.150 |
| Near-duplicate use case pairs, total      |      6 |         11 |         5 |
| Writer time, median s (self-check incl.)  |      – |       17.8 |       4.8 |
| Writer calls per draft, median            |      – |          2 |         1 |
| Writer tokens out, median                 |      – |        557 |       269 |
| Time to diagram, median s                 |   57.8 |       80.3 |      52.9 |

| Pair                   | Metric          | Wins | Ties | Losses |     p | Verdict (protocol §6)       |
| ---------------------- | --------------- | ---: | ---: | -----: | ----: | --------------------------- |
| writer-1.1 → writer-ft | **use case F1** |   22 |   12 |     10 | 0.050 | no evidence of a difference |
| writer-1.1 → writer-ft | class F1        |   17 |   12 |     15 | 0.860 | no evidence of a difference |
| writer-1.1 → writer-ft | succeeded       |    2 |   38 |      4 | 0.688 | no evidence of a difference |
| direct → writer-ft     | **use case F1** |   20 |   11 |     13 | 0.296 | no evidence of a difference |
| direct → writer-ft     | class F1        |   19 |    6 |     19 | 1.000 | no evidence of a difference |
| direct → writer-ft     | succeeded       |    6 |   35 |      3 | 0.508 | no evidence of a difference |

- **Main question: no verdict.** writer-ft won 22 inputs and lost 10 on use case F1; the exact two-sided p is
  0.0501, just above the 0.05 fixed in advance (23 wins would have given 0.035). The wording stays "no evidence of a
  difference"; the direction favours writer-ft, and it is not reinterpreted.
- Description only: writer-ft writes its draft in 4.8 s instead of 17.8 s (one 4B call instead of two 8B calls), with
  about half the output tokens; its diagrams have fewer near-duplicate use cases (5 pairs vs 11) and the highest mean
  use case F1 in English, Vietnamese, seen and unseen domains — but not on the 8 golden sources (0.150 vs 0.177 for
  writer-1.1 and 0.218 direct). Against `direct` there is no difference in F1; writer-ft gives more first answers that
  are lint-clean (14 inputs vs 3) and fewer repair rounds.
- **Demo default (protocol §6 rule):** neither the primary metric nor `succeeded` says "writer-1.1 better" and
  writer-ft's median writer time is lower, so the rule recommends writer-ft. **The owner chose writer-ft on 2026-12-05:**
  it is now the AI service's default (`AI_WRITER_PROMPT=writer-ft-1.0`; `writer-1.1` stays selectable). Not measured here: a
  draft written with the user's answers to the clarifying questions (no clarify arm), which the product uses.
- Deviations, none of them touching inputs, arms, metrics or decisions: the models were served from the notebook's
  interactive session (its committed version stayed queued); the tunnel cell of the notebook was changed after the
  protocol was fixed (retries, cloudflared's message printed); the run was paused once from 12:16 to 12:31 for a
  manual test of the panel and resumed with the same command (AI service recreated with the arm's settings, cache
  purged, the input in progress — `direct` t33 — run again in a new project).

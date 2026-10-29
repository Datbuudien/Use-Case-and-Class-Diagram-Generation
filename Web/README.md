# UML Collab — Web platform

Web part of the graduation project **"Collaborative Use Case & Class Diagram design with AI generation"**:
manual editing of both diagrams, realtime collaboration, and generation/editing of diagrams from a requirements text by
a fine-tuned LLM served behind an AI gateway.

> Status: **feature complete** — the editor for both diagrams (lint overlay, JSON/PNG/SVG/PlantUML export and
> import), realtime collaboration with snapshots, sharing by link with owner/editor/viewer roles, AI generation and
> AI edits through LiteLLM with validation and repair, per-user token quotas and usage dashboards, all behind one
> gateway, with unit, integration, end-to-end and load tests. To run it on a new machine, start with
> [Running from a clean clone](#running-from-a-clean-clone).

## Architecture

```
                         ┌──────────────────────────┐
  Browser (React) ──────►│ API Gateway              │──► auth      (JWT, JWKS, sessions)
        │   WebSocket    │ JWT verify · rate limit  │──► project   (projects, members, share links)
        └───────────────►│ quota · /ws routing      │──► ai        (jobs, validate/repair, usage events)
                         └──────────────────────────┘──► stats     (usage, quotas, dashboards)
                                     │ /ws
                                     ▼
                       collab (Hocuspocus + Yjs, one document per project)
                                     │
      ┌──────────────┬──────────────┼───────────────┬───────────────────┐
      ▼              ▼              ▼               ▼                   ▼
  PostgreSQL       Redis        RabbitMQ       MinIO (optional)  LiteLLM (AI gateway)
  schema/service   cache, quota  usage events   unused so far     Ollama model · Gemini fallback
```

Key design decisions:

1. **One contract**: diagrams are exchanged as an intermediate JSON representation (IR, schema v1.2). The editor, the AI
   pipeline, exports and the training dataset all speak it. Layout (`x, y, w, h`) is not part of the IR.
2. **Realtime data lives in Yjs** (CRDT); the AI writes into the same document as another participant.
3. **The model never produces coordinates**; layout is computed with ELK.
4. **One entry point**: every request goes through the gateway; internal endpoints are never exposed.

## Repository layout

| Path                    | Contents                                                          | Status |
| ----------------------- | ----------------------------------------------------------------- | ------ |
| `packages/diagram-core` | IR schema (zod), lint, Yjs document model and commands, ELK       | ✅     |
| `infra/`                | Docker Compose stack, Postgres init, LiteLLM config, scripts      | ✅     |
| `apps/web`              | React + Vite: accounts, project list, editor, usage dashboards    | ✅     |
| `services/auth`         | Accounts, sessions, JWT signing and JWKS                          | ✅     |
| `services/gateway`      | Spring Cloud Gateway: the single entry point                      | ✅     |
| `services/project`      | Projects, members, share links, collaboration tokens              | ✅     |
| `services/stats`        | Usage statistics: AI events, daily totals per user and model      | ✅     |
| `services/collab`       | Hocuspocus collaboration server (Yjs, one doc per project)        | ✅     |
| `services/ai`           | FastAPI AI orchestration                                          | ✅     |
| `e2e/`                  | Playwright: editor, API, realtime and full-flow suites; load test | ✅     |

## Running from a clean clone

These steps were last checked on 2026-10-29 on a machine with nothing cached: an empty Docker engine (no images, no
build cache, no volumes), a fresh clone, no `infra/.env` and no keys. `npm run stack:up` took about 9 minutes there
(550 s), almost all of it pulling base images and building the six service images; later runs take under a minute.
`npm run stack:e2e` on top of it took another 81 s.

### What the machine needs

| Need                    | Details                                                                                          |
| ----------------------- | ------------------------------------------------------------------------------------------------ |
| Git                     | to clone; line endings are pinned by `.gitattributes`, so `core.autocrlf` on Windows is fine     |
| Docker with Compose v2  | Docker Desktop (Windows, macOS) or Docker Engine (Linux); `docker compose`, not `docker-compose` |
| Node.js **22.13+**, npm | runs the npm scripts; every service is built inside Docker, so no JDK or Python is needed        |
| Disk, memory            | about 10 GB for images and build cache; the running stack uses about 3 GB of RAM                 |
| Free ports (127.0.0.1)  | 8080 gateway, 5432 Postgres, 6379 Redis, 5672 + 15672 RabbitMQ, 4000 LiteLLM                     |
| Network                 | Docker Hub, ghcr.io, Maven Central, the npm registry and PyPI on the first run                   |

The commands below are the same in bash, zsh and PowerShell.

### Steps

```bash
git clone https://github.com/Datbuudien/Use-Case-and-Class-Diagram-Generation.git
cd Use-Case-and-Class-Diagram-Generation/Web
npm run stack:up          # no `npm install` needed for this step
npm run stack:ps          # ten services, each Up … (healthy)
```

On its first run `stack:up` creates `infra/.env` with a random secret for every password and key, and an RS256 key
pair in `infra/secrets/`; both are git-ignored and kept on later runs. It then builds the images and returns once
every health check passes — or exits non-zero naming the service that failed (`npm run stack:logs` shows why).

The gateway on http://localhost:8080 is the only way in:

```bash
curl -i http://localhost:8080/api/projects      # 401 with a problem document: up, and asking for a sign-in
```

To use the app in a browser, either run the dev server against the stack:

```bash
npm ci                    # once; installs the JavaScript workspaces from the lockfile
npm run dev -w apps/web   # http://localhost:5173 — proxies /api and /ws to the gateway
```

or start the production build of the web app with a stand-in model instead:

```bash
npm run stack:e2e         # http://localhost:5180, AI answered by a deterministic mock model
```

Register an account on the sign-in page; there are no seeded accounts. Everything except AI generation works with no
model at all — an AI request then ends as failed with `model-error`. To have a model answer, see
[AI model](#ai-model).

To stop: `npm run stack:down` (data is kept in Docker volumes); `npm run stack:down -- -v` also deletes the data.
After `stack:e2e`, stop with `npm run stack:e2e:down`.

### AI model

LiteLLM sends every AI request to the alias `uml-default`, served by an Ollama server named in `infra/.env`:
`OLLAMA_BASE_URL` (default: Ollama on the host, `http://host.docker.internal:11434`) and `UML_LITELLM_MODEL`. Pick
one, then run `npm run stack:up` again so LiteLLM reads the change:

- **The base model**, no fine-tuning: install [Ollama](https://ollama.com), `ollama pull qwen3:8b`. This is the
  default of `UML_LITELLM_MODEL`.
- **The fine-tuned model**: the GGUF (`uml-qwen3-8b-v1.1-q4_k_m.gguf`, 5 GB, sha256 `2d914a6d…20f2f`) is an output of
  the training notebook and is not in git. Put it in `infra/ollama/models/`, run `npm run ollama:create` (registers it
  with the local Ollama; the smoke test after it needs the git-ignored dataset and is skipped without it), then set
  `UML_LITELLM_MODEL=ollama_chat/uml-qwen3-8b:v1.1`.
- **A remote Ollama** already serving the model, e.g. the Kaggle notebook behind a tunnel:
  `npm run model:url -- https://<host>` writes both settings and restarts LiteLLM.

`GEMINI_API_KEY` adds Google Gemini as the fallback behind `uml-default`. `AI_PIPELINE=stub` walks a job through its
progress stages without calling any model. Jobs run one at a time (`AI_WORKER_CONCURRENCY=1`, one GPU), and each
account may spend `AI_DAILY_TOKEN_QUOTA` tokens a day (200 000 by default).

### Troubleshooting

- **A port is already in use**: another Postgres, Redis or RabbitMQ on the machine. Stop it, or change the published
  port in `infra/docker-compose.yml`.
- **`dependency failed to start: container … is unhealthy`**: `npm run stack:logs` shows the failing service's log.
- **`AccessDeniedException: /run/secrets/jwt-private.pem`** (Linux, macOS): the keys must be readable by the user the
  auth container runs as. `stack:up` makes them so; run it again rather than `docker compose up` directly.
- **MinIO** is not part of the stack: no service uses it, and its images are no longer published (see the comment in
  `infra/docker-compose.yml`).

## Development

### Prerequisites

- Node.js **22.13+** and npm (22.22+ recommended: some web dependencies declare it)
- JDK **21+** for the Java services (the Maven wrapper in each service needs no local Maven)
- Python **3.11+** (only to regenerate IR parity fixtures and for the AI service tests)
- Docker Desktop / Docker Engine with Compose v2 (local stack, Testcontainers)
- Git Bash or another POSIX shell for `infra/scripts/*.sh` on Windows

### Getting started

```bash
cd Web
npm install
npm run lint && npm run typecheck && npm test
```

### Running the app

```bash
npm run stack:up         # the whole platform behind the gateway on :8080
npm run dev -w apps/web  # http://localhost:5173
```

Register an account, sign in, and the home page lists the projects you own and the ones shared with you. The dev
server proxies `/api` to the gateway on port 8080 so the browser talks to a single origin — the refresh cookie is
`SameSite=Strict` and a cross-origin call would never carry it, which would sign you out on every reload. `/ws` is
proxied the same way, which is how the editor reaches the collaboration server.

### Editing a project together

Open a project from the list to edit it at `/p/<project id>`. The diagrams come from the collaboration server, so the
same project opened in two windows (or by two accounts) is one document: each side sees the other's changes, their
pointer on the canvas, their avatar in the header and an outline around what they have selected. Undo only ever takes
back your own work.

The editor appears once the document has arrived — never before, or an element added to a still-empty document would
end up duplicated next to the real content. The header says whether the tab is connected and warns when changes have
been waiting to reach the server; edits made while the connection is down are kept and sent on reconnect. Someone who
was shared the project as a viewer gets the same diagrams with every editing action switched off.

Set `VITE_COLLAB_WS_URL` only to reach a collaboration server that is not behind the gateway of this origin; by
default the app connects to `/ws/collab` on the origin it is served from.

### Editor playground

```bash
npm run dev -w apps/web  # http://localhost:5173/playground
```

The playground (development builds only) edits a document kept in the browser tab — nothing is sent to a server or
stored, and no account is needed. Open `../ml/schema/samples/sample_*.json` from the toolbar to load both diagrams of
a dataset sample, edit them, check the problems panel (the same lint rules as the dataset), then export the open
diagram as IR JSON, PNG or SVG.

### Collaboration server

```bash
cd services/collab
npm test                 # needs Docker: the tests start Postgres and a real server on a random port
npm run dev              # tsx, reads DATABASE_URL and JWKS_URL from the environment
```

One Yjs document per project, named by the project id. A socket is opened with the short-lived collaboration token
the project service hands out: the server checks it against the key set of auth, refuses a token minted for another
project, and marks a viewer's connection read-only so their edits are dropped rather than trusted not to happen.

Each document is written to `collab.documents` a few seconds after the last change — both as Yjs state and as the
diagrams exported to IR, so the other services can read a project with plain SQL instead of loading a CRDT. A project
opened for the first time is given one use case and one class diagram by the server, not by the browser, so two
people opening it at the same moment do not create two pairs.

It has no port on the host: the browser reaches it through the gateway at `/ws/collab`. Setting `COLLAB_REDIS_URL`
turns on the Redis extension so several instances can serve the same document: updates travel between instances
through Redis, so a socket may land on any of them and no sticky routing is needed. A disconnect asked of one instance
is passed on to the others, and every instance binds a queue of its own for `project.deleted`, so each closes its own
sockets and unloads its own copy. `infra/docker-compose.scale.yml` runs two instances behind a round-robin nginx for
both the sockets and the internal API.

A second port, `1235`, carries the API the other services call: reading a diagram as IR, writing what the AI
produced, and managing snapshots. It is not published either, and the gateway answers 404 to every `/internal` path,
so nothing from a browser can reach it; a caller proves itself with the `X-Internal-Token` every service shares. An
apply refuses IR that would not pass the lint, takes a `before_ai` snapshot, writes the diagrams in one transaction,
places the nodes the model gave no coordinates for, and records what changed so the open editors can mark it. The
exact contract is in `docs/handoff/W5-WEB.md`, with examples in `services/collab/contract/`.

Snapshots (`collab.snapshots`) are how an AI change is taken back: changes that arrive over the network are in
nobody's undo stack. A restore is applied to the live document as a new change, never by putting the old document in
place of the one people are editing. Deleting a project publishes `project.deleted`, and the service then closes the
sockets and forgets the document and its snapshots.

### API end-to-end suite

Exercises the running platform through the gateway and nothing else: registration, sign-in, refresh rotation and
sign-out, then a project shared by link with a second account that may open it but not rename it, and the
collaboration token that carries the viewer role.

```bash
npm run stack:up         # the suite refuses to start, with this instruction, if the platform is not up
npm run test:api
```

It runs one test at a time on purpose: every test signs in, and a machine making a burst of sign-in attempts is
exactly what the gateway rate limits. Where a call is refused with `Retry-After`, the suite waits and retries, as any
client should.

### Full-flow end-to-end suite

The whole product in one test, on the stack as it is deployed: the web app is a production build behind nginx, which
also proxies `/api` and `/ws` to the gateway, so the browser only ever talks to one origin and no Vite dev server is
involved. Two people sign up through the form, one creates a project, draws an actor, a use case and the association
between them, walks back to the project list with the button in the editor, invites the other by share link; the
second accepts the link, lands in the editor and adds a use case of their own that appears for the first; then the
finished diagram is exported and checked against the IR lint rules, and a reload keeps both session and document.
Beside it, `ai.spec.ts` drives AI generation and edits against a deterministic mock model, and `quota.spec.ts` has an
administrator lower a user's daily token limit from the admin page until the AI panel and the platform refuse them.
The e2e overlay makes `e2e-admin@uml.local` an administrator for that (on top of `ADMIN_EMAILS`); the account is
created on the first run.

Every step goes through the interface. Nothing here reaches the API directly, so a step that could not be done by
hand is not done here either.

```bash
npx playwright install chromium   # once per machine
npm run stack:e2e                 # the whole platform, web app included, on http://localhost:5180
npm run test:flow
npm run stack:e2e:down
```

`stack:e2e` is `docker-compose.yml` plus `docker-compose.e2e.yml` in the same compose project, not a second stack —
two would fight over every published port. It starts only what the suites need (no MinIO, no LiteLLM) and adds the
`web` container. That container outlives a later plain `npm run stack:up`, which only reports it as an orphan; to be
rid of it, use `npm run stack:e2e:down`. Set `E2E_WEB_PORT` to move it off 5180, and see the logs of a failed run
with `npm run stack:e2e:logs`.

The same stack answers the other two browser suites — `E2E_BASE_URL=http://localhost:5180 npm run test:realtime`
runs them against the production bundle instead of the dev server. This is what CI does.

### Realtime end-to-end suite

Two and three browser contexts against the whole platform: what one person adds appears for the other, a reload
keeps both the session and the diagram, a viewer can watch but not edit, and a snapshot taken by one of them is
restored for everybody at once.

```bash
npm run stack:up
npx playwright install chromium   # once per machine
npm run test:realtime             # starts the Vite dev server itself when it is not already running
```

The browser reaches the platform through the dev server on its own origin, never the gateway directly: the refresh
cookie is `SameSite=Strict` and the collaboration socket is proxied on the same origin, so any other route would
fail for reasons that have nothing to do with the feature under test. Naming an origin with `E2E_BASE_URL` says the
app is already being served — by `npm run stack:e2e`, say — and then no dev server is started.

### Collaboration latency

```bash
npm run stack:up
npm run load:collab -- --clients 2,10 --seconds 60
```

One account per client, all joined to one project through a share link, each with its own socket through the
gateway. One writes a timestamp five times a second; the others record how long it took to arrive. Results, with
the machine they were taken on and what the numbers do and do not say, are in `docs/measurements`.

### Editor end-to-end test

```bash
npx playwright install chromium   # once per machine
npm run test:e2e                  # starts the Vite dev server itself when it is not already running
```

This one needs no backend. The smoke test opens `sample_007.json`, checks every node and relation against the file,
adds a class with an inheritance and verifies that the exported IR passes lint. The report of a failed run is in
`e2e/playwright-report`.

### IR contract parity

The Python schema and lint rules of the dataset are the source of truth. `@uml/diagram-core` ports them to
TypeScript, and the parity test replays fixtures through the TypeScript linter, comparing error by error against what
the Python linter produced. The fixtures come from two places:

- **`../ml/schema/contract/`** — the published contract: JSON Schema documents plus one fixture per sample and per
  reviewed mutation. Authoritative, versioned and hashed; the test checks every file against `manifest.json` and
  refuses to run if the manifest's schema version is not the one this package ports.
- **`packages/diagram-core/test/golden/lint-cases.jsonl`** — extra mutations of the same samples, reaching the rules
  the published fixtures happen not to trigger. Expectations are produced by running the **Python** linter, never
  written by hand.

Both are needed: the published contract alone exercises about half the rules, so a test asserts that the two
together reach every rule the package ports.

```bash
npm run setup:python     # creates Web/.venv and installs the uml_schema package from ../ml/schema
npm run gen:golden       # regenerate the supplementary fixtures after the Python rules change
npm run check:golden     # CI gate: fails if they are stale
```

Neither source is regenerated by the test run, so a fixture cannot quietly be made to agree with a drifting port.
To verify the published contract from the dataset side, run `python -m uml_schema.export_contract --check` in
`../ml/schema`.

### Auth service

```bash
cd services/auth
./mvnw verify            # PowerShell: .\mvnw.cmd verify — needs Docker for the Testcontainers tests
./mvnw spring-boot:run   # reads the key pair from ../../infra/secrets
```

It signs every JWT of the platform (access tokens for the API, collaboration tokens for the WebSocket) and publishes
the public key at `/.well-known/jwks.json`; every other service verifies tokens against it. Sessions are opaque
refresh tokens kept in Redis as hashes and rotated on every use.

```bash
npm run stack:up                                     # starts it with Postgres and Redis
curl -X POST http://localhost:8080/api/auth/register \
  -H 'Content-Type: application/json' \
  -d '{"email":"me@uml.local","password":"correct horse battery","displayName":"Me"}'
```

The service has no port of its own on the host: every call reaches it through the gateway, exactly as the browser
does.

### Project service

```bash
cd services/project
./mvnw verify            # PowerShell: .\mvnw.cmd verify — needs Docker for the Testcontainers tests
./mvnw spring-boot:run
```

It owns projects, their members and the invitation links that add new ones. One permission table (owner, editor,
viewer) decides every request, and a caller who is not a member is answered like a project that does not exist.
Diagrams are not stored here: they live in the collaboration document, so there is only one source of truth for
their content. Deleting a project is a soft delete and announces `project.deleted` once the change is committed.

```bash
npm run stack:up                                      # starts it with Postgres, RabbitMQ and auth
TOKEN=...                                             # an access token from POST /api/auth/login
curl -X POST http://localhost:8080/api/projects \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"name":"Hệ thống bán vé"}'
```

Share links are handed out once and stored only as a digest: `POST /projects/{id}/share-links` answers with the raw
token, `POST /api/share/{token}/redeem` turns whoever holds it into a member, and redeeming never lowers a role
somebody already has.

Snapshots are proxied, not stored: `GET|POST /api/projects/{id}/snapshots` and `POST .../{snapshotId}/restore` check
the role here and pass the question to the collaboration service, which keeps them with the document they belong to.
Losing access reaches an open tab the same way — removing a member, or moving them down to a weaker role, closes the
sockets of that project once the change is committed, and the ticket everyone reconnects with is minted from the
membership as it is now.

### Stats service

```bash
cd services/stats
./mvnw verify            # PowerShell: .\mvnw.cmd verify — needs Docker for the Testcontainers tests
```

It counts what the AI costs. Every model call announces `usage.recorded` and every job status change `ai.job.*` on
the `uml.events` exchange; this service binds its own durable queue `stats.usage` to both and stores each event once,
keyed by its `eventId` — a redelivered or republished copy changes nothing. Each call also adds to the totals of its
day (Asia/Ho_Chi_Minh, the day of the token quota), user and model: requests, tokens in and out, cost, notional cost
and failed calls. A call answered from the LiteLLM cache counts as a request but charges no tokens. Latency
percentiles are not stored anywhere: they cannot be added up, so they are computed from the event rows when asked.

A message that cannot be read (not JSON, a missing or malformed field, an unknown envelope version) goes straight to
`stats.usage.dlq`; one the database refuses is retried with backoff first. Since storing is idempotent, moving the
dead letter queue back onto `stats.usage` (RabbitMQ management UI, port 15672) is always safe.

The reports are served through the gateway under `/api/stats`, all of them computed when asked:

| Path                                                                               | Who                    | What                                                                                |
| ---------------------------------------------------------------------------------- | ---------------------- | ----------------------------------------------------------------------------------- |
| `GET /api/stats/me/usage?granularity=day\|week\|month&from&to`                     | anyone signed in       | own usage per period, empty periods as zeros                                        |
| `GET /api/stats/me/quota`                                                          | anyone signed in       | today's tokens, the limit, what is left, when it resets                             |
| `GET /api/stats/projects/{id}/usage?granularity&from&to`                           | members of the project | every member's calls on it, per period and per member                               |
| `GET /api/stats/admin/overview?from&to`                                            | ADMIN                  | totals, top users, error/repair/fallback/cache-hit rates, latency p50/p95 per model |
| `GET /api/stats/admin/quotas`, `GET\|PUT\|DELETE /api/stats/admin/quotas/{userId}` | ADMIN                  | per-user daily token limits                                                         |

Days are Vietnamese calendar days, ISO weeks start on Monday, and a report covers at most 366 days (the last 30 days,
12 weeks or 12 months when no range is given). Latency percentiles come from `percentile_cont` over the calls a model
really answered — status ok and not from the cache — and every rate is a share of all calls in the period. A project's
usage is checked against the project service's membership answer; anybody else is told the project does not exist.

An administrator's limit for one user lives in Redis as `quota:limit:{userId}`, a plain number without expiry that the
gateway and the AI service read on every request; without one the default `AI_DAILY_TOKEN_QUOTA` applies. 0 stops the
user from starting AI jobs, `DELETE` puts them back on the default.

In the web app, **Sử dụng AI** (`/usage`) shows a signed-in user today's quota, tokens per day over 7, 30 or 90 days
and their recent AI jobs in every project, plus their account id to send an administrator. **Quản trị** (`/admin`),
offered to ADMIN accounts only, shows the KPIs, latency p50/p95 per model, the top users and the per-user limit
editor. The AI panel in the editor shows the quota above its forms and turns it into an alert from 80 % on.

### Gateway

```bash
cd services/gateway
./mvnw verify            # PowerShell: .\mvnw.cmd verify — needs Docker for the Testcontainers tests
```

Every call from the browser goes through it on port 8080, and no other service publishes a port. It verifies the
token against the key set of auth before anything is routed, throws away the `X-User-*`, `X-Internal-*` and
`X-Forwarded-*` headers a client may have sent, and writes its own, so a service can trust who is calling (and
verifies the token a second time regardless). Internal and management endpoints answer 404 whoever asks. Calls are
rate limited in Redis: per address where nobody is signed in yet, per account everywhere else.

```bash
curl -i http://localhost:8080/api/projects                      # 401, a problem document
curl -i http://localhost:8080/internal/tokens/collab            # 404, as if it did not exist
```

A service that is down is answered with 503 and a problem document rather than anything invented. `/ws/collab` is
forwarded to the collaboration server, which authenticates the socket with its own short-lived token.

### Local infrastructure

```bash
npm run stack:up         # first run creates infra/.env and the JWT key pair, then waits for health checks
npm run stack:ps
npm run stack:down       # add `-- -v` to also delete volumes
bash infra/scripts/gen-jwt-keys.sh   # the same RS256 key pair with openssl, if you prefer (infra/secrets/, git-ignored)
```

| Service    | Local URL                                                                   |
| ---------- | --------------------------------------------------------------------------- |
| PostgreSQL | `localhost:5432` (database `uml`, one role + schema per service)            |
| Redis      | `localhost:6379`                                                            |
| RabbitMQ   | `localhost:5672`, management UI http://localhost:15672                      |
| MinIO      | only with `--profile storage` (unused; see the comment in the compose file) |
| LiteLLM    | http://localhost:4000 (`uml-default` → Ollama, `uml-fallback` → Gemini)     |
| Web app    | http://localhost:5180 — only with `npm run stack:e2e` (see below)           |

Ollama is expected on the host (`OLLAMA_BASE_URL=http://host.docker.internal:11434`); alternatively run
`docker compose -f infra/docker-compose.yml --profile ollama up -d ollama` and point `OLLAMA_BASE_URL` at `http://ollama:11434`.

`infra/docker-compose.e2e.yml` overlays the same stack with the web app itself — a production build behind nginx,
which serves the single page application and proxies `/api` and `/ws` to the gateway. It is how the end-to-end
suites and CI meet the platform, and it is the closest thing here to a deployment: `npm run stack:e2e`, then
http://localhost:5180.

## Conventions

- TypeScript: strict mode, named exports, zod validation at every boundary, no `any`.
- Formatting: Prettier (`npm run format`), linting: ESLint flat config.
- Commits: Conventional Commits (`feat(diagram-core): …`).
- Secrets: only in `infra/.env` / `infra/secrets/` (both git-ignored); `infra/.env.example` documents every key.

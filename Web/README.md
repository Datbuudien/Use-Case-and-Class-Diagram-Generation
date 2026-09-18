# UML Collab — Web platform

Web part of the graduation project **"Collaborative Use Case & Class Diagram design with AI generation"**:
manual editing of both diagrams, realtime collaboration, and generation/editing of diagrams from a requirements text by
a fine-tuned LLM served behind an AI gateway.

> Status: **editor and API** — shared IR package (`@uml/diagram-core`), the browser editor for both diagrams on a
> local document (lint overlay, JSON/PNG/SVG export), and the first half of the platform behind one gateway:
> accounts and sessions, projects, members and share links. Realtime collaboration, AI generation and the statistics
> dashboard are added milestone by milestone.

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
  PostgreSQL       Redis        RabbitMQ          MinIO        LiteLLM (AI gateway)
  schema/service   cache, quota  usage events     exports      Ollama model · Gemini fallback
```

Key design decisions:

1. **One contract**: diagrams are exchanged as an intermediate JSON representation (IR, schema v1.2). The editor, the AI
   pipeline, exports and the training dataset all speak it. Layout (`x, y, w, h`) is not part of the IR.
2. **Realtime data lives in Yjs** (CRDT); the AI writes into the same document as another participant.
3. **The model never produces coordinates**; layout is computed with ELK.
4. **One entry point**: every request goes through the gateway; internal endpoints are never exposed.

## Repository layout

| Path                    | Contents                                                     | Status                 |
| ----------------------- | ------------------------------------------------------------ | ---------------------- |
| `packages/diagram-core` | IR schema (zod), lint, Yjs document model and commands, ELK  | ✅                     |
| `infra/`                | Docker Compose stack, Postgres init, LiteLLM config, scripts | ✅ infrastructure only |
| `apps/web`              | React + Vite editor                                          | ✅ local editor        |
| `services/auth`         | Accounts, sessions, JWT signing and JWKS                     | ✅                     |
| `services/gateway`      | Spring Cloud Gateway: the single entry point                 | ✅                     |
| `services/project`      | Projects, members, share links, collaboration tokens         | ✅                     |
| `services/stats`        | Usage and quota dashboards                                   | planned                |
| `services/collab`       | Hocuspocus collaboration server                              | planned                |
| `services/ai`           | FastAPI AI orchestration                                     | planned                |
| `e2e/`                  | Playwright end-to-end and load tests                         | ✅ editor smoke test   |

## Prerequisites

- Node.js **22.13+** and npm (22.22+ recommended: some web dependencies declare it)
- JDK **21+** for the Java services (the Maven wrapper in each service needs no local Maven)
- Python **3.11+** (only to regenerate IR parity fixtures)
- Docker Desktop / Docker Engine with Compose v2 (local stack)
- Git Bash or another POSIX shell for `infra/scripts/*.sh` on Windows

## Getting started

```bash
cd Web
npm install
npm run lint && npm run typecheck && npm test
```

### Editor

```bash
npm run dev -w apps/web  # http://localhost:5173/playground
```

The playground (development builds only) edits a document kept in the browser tab — nothing is sent to a server or
stored. Open `../ml/schema/samples/sample_*.json` from the toolbar to load both diagrams of a dataset sample, edit
them, check the problems panel (the same lint rules as the dataset), then export the open diagram as IR JSON, PNG or
SVG.

### End-to-end tests

```bash
npx playwright install chromium   # once per machine
npm run test:e2e                  # starts the Vite dev server itself when it is not already running
```

The smoke test opens `sample_007.json`, checks every node and relation against the file, adds a class with an
inheritance and verifies that the exported IR passes lint. The report of a failed run is in `e2e/playwright-report`.

### IR contract parity

The Python schema and lint rules of the dataset (`../ml/schema/uml_schema/models.py`, `../ml/schema/uml_schema/lint.py`)
are the source of truth.
`@uml/diagram-core` ports them to TypeScript and proves equivalence with golden cases generated **by the Python code**:

```bash
npm run setup:python     # creates Web/.venv and installs the uml_schema package from ../ml/schema
npm run gen:golden       # regenerate packages/diagram-core/test/golden/lint-cases.jsonl
npm run check:golden     # CI gate: fails if the golden file is stale
```

The parity test fails with an explicit message when any contract source file changes, and verifies every golden
sample against the frozen dataset checksums (`freeze_manifest.json`) when present.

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
curl -i http://localhost:8080/api/ai/jobs -H "Authorization: Bearer $TOKEN"   # 503 until the AI service exists
```

Routes for the AI and statistics services are declared already; until those services run, a call to them says the
feature is unavailable rather than returning anything invented. `/ws/collab` is forwarded to the collaboration
server, which authenticates the socket with its own short-lived token.

### Local infrastructure

```bash
npm run stack:up         # first run creates infra/.env and the JWT key pair, then waits for health checks
npm run stack:ps
npm run stack:down       # add `-- -v` to also delete volumes
bash infra/scripts/gen-jwt-keys.sh   # the same RS256 key pair with openssl, if you prefer (infra/secrets/, git-ignored)
```

| Service    | Local URL                                                               |
| ---------- | ----------------------------------------------------------------------- |
| PostgreSQL | `localhost:5432` (database `uml`, one role + schema per service)        |
| Redis      | `localhost:6379`                                                        |
| RabbitMQ   | `localhost:5672`, management UI http://localhost:15672                  |
| MinIO      | API http://localhost:9000, console http://localhost:9001                |
| LiteLLM    | http://localhost:4000 (`uml-default` → Ollama, `uml-fallback` → Gemini) |

Ollama is expected on the host (`OLLAMA_BASE_URL=http://host.docker.internal:11434`); alternatively run
`docker compose -f infra/docker-compose.yml --profile ollama up -d ollama` and point `OLLAMA_BASE_URL` at `http://ollama:11434`.

## Conventions

- TypeScript: strict mode, named exports, zod validation at every boundary, no `any`.
- Formatting: Prettier (`npm run format`), linting: ESLint flat config.
- Commits: Conventional Commits (`feat(diagram-core): …`).
- Secrets: only in `infra/.env` / `infra/secrets/` (both git-ignored); `infra/.env.example` documents every key.

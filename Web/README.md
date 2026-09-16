# UML Collab — Web platform

Web part of the graduation project **"Collaborative Use Case & Class Diagram design with AI generation"**:
manual editing of both diagrams, realtime collaboration, and generation/editing of diagrams from a requirements text by
a fine-tuned LLM served behind an AI gateway.

> Status: **foundation** — monorepo, shared IR package (`@uml/diagram-core`) and local infrastructure.
> Editor, services and AI integration are added milestone by milestone.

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

| Path                                           | Contents                                                     | Status                 |
| ---------------------------------------------- | ------------------------------------------------------------ | ---------------------- |
| `packages/diagram-core`                        | IR schema (zod), lint rules, relation rules, parity fixtures | ✅                     |
| `infra/`                                       | Docker Compose stack, Postgres init, LiteLLM config, scripts | ✅ infrastructure only |
| `apps/web`                                     | React + Vite editor                                          | planned                |
| `services/gateway`, `auth`, `project`, `stats` | Spring Boot services                                         | planned                |
| `services/collab`                              | Hocuspocus collaboration server                              | planned                |
| `services/ai`                                  | FastAPI AI orchestration                                     | planned                |
| `e2e/`                                         | Playwright end-to-end and load tests                         | planned                |

## Prerequisites

- Node.js **22.13+** and npm
- Python **3.11+** (only to regenerate IR parity fixtures)
- Docker Desktop / Docker Engine with Compose v2 (local stack)
- Git Bash or another POSIX shell for `infra/scripts/*.sh` on Windows

## Getting started

```bash
cd Web
npm install
npm run lint && npm run typecheck && npm test
```

### IR contract parity

The Python schema and lint rules of the dataset (`../Sample/models.py`, `../Sample/lint.py`) are the source of truth.
`@uml/diagram-core` ports them to TypeScript and proves equivalence with golden cases generated **by the Python code**:

```bash
npm run setup:python     # creates Web/.venv with the contract source requirements
npm run gen:golden       # regenerate packages/diagram-core/test/golden/lint-cases.jsonl
npm run check:golden     # CI gate: fails if the golden file is stale
```

The parity test fails with an explicit message when any contract source file changes, and verifies every golden
sample against the frozen dataset checksums (`freeze_manifest.json`) when present.

### Local infrastructure

```bash
npm run stack:up         # first run creates infra/.env with random local secrets, then waits for health checks
npm run stack:ps
npm run stack:down       # add `-- -v` to also delete volumes
bash infra/scripts/gen-jwt-keys.sh   # RS256 key pair for the auth service (infra/secrets/, git-ignored)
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

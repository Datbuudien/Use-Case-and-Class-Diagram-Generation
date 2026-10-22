# AI service

FastAPI service that runs AI jobs on a project — **generate** a use case and a class diagram from requirements, or
**edit** one diagram from an instruction — and reports their progress as server-sent events. Browsers reach it only
through the gateway, under `/api/ai`.

Every model call goes through LiteLLM under the alias `uml-default` (fallback to Gemini is LiteLLM's configuration);
every prompt comes from `uml_schema.prompts`; every answer must be one complete diagram; the collaboration service
writes it and computes what changed.

## API

| Method   | Path                                        | Answer                                                                                          |
| -------- | ------------------------------------------- | ----------------------------------------------------------------------------------------------- |
| `POST`   | `/ai/jobs`                                  | `202 {jobId}` — body `{projectId, task, prompt, language, targets?, diagramId?}`                |
| `GET`    | `/ai/jobs/{id}`                             | the job, its steps, the `changeSet` and `snapshotId` once applied                               |
| `DELETE` | `/ai/jobs/{id}`                             | cancels a queued or running job; `409 job-finished` afterwards                                  |
| `GET`    | `/ai/jobs?mine=true&projectId=&page=&size=` | the caller's jobs (optionally of one project), newest first, prompt shortened to 120 characters |
| `GET`    | `/ai/jobs/{id}/events`                      | `text/event-stream`, resumable with `Last-Event-ID`                                             |
| `POST`   | `/ai/export/plantuml`                       | `{projectId, diagramId, title?, showIds?, legend?}` → PlantUML text (viewer+)                   |

- `task`: `generate` (`targets` ⊆ `usecase`, `class`; both by default) or `edit` (`diagramId` required, no `targets`).
- `requirements` (edit only, optional): what the diagram answers. Without it the prompt of the project's last
  successful generate is used, and failing that the instruction itself (`requirementsSource` on the job says which).
- `language`: `vi` or `en`. `prompt`: 1–8 000 characters after control characters are removed; longer is refused,
  never cut.
- Every call needs `Authorization: Bearer <access token>`; the token is verified here against the auth service's key
  set (`aud=uml-api`). Starting a job needs the **editor** or **owner** role, asked from the project service's
  internal access endpoint: a viewer gets `403`, a project the caller cannot see `404`.
- One queued or running job per project; a second one gets `409 job-in-progress`.
- A job can be cancelled until it starts writing to the document; from `applying` on, `DELETE` answers
  `409 job-applying`.
- Jobs are visible to the account that started them only; anybody else gets `404`.
- Errors are RFC 9457 problem details, like the rest of the platform.

### Events

`queued → generating_usecase → repairing → generating_class → applying`, then exactly one of `done`, `failed` or
`cancelled`, after which the stream ends. `repairing` carries `{step, attempt, lintErrors}`; `failed` carries
`{error: {code, message, lintErrors?}}`; `done` carries `{snapshotId, changeSet}` — the change set computed by the
collaboration service, never text written by the model.

## Pipeline

1. **Generate** — use case diagram first, then the class diagram with the accepted use case JSON in context (a
   class-only job takes the project's use case diagram, or generates one for context without applying it).
   **Edit** — the live diagram is read from the collaboration service (`/ir`), the model returns the whole edited
   diagram, and it is applied with the export's `idToKey` so untouched elements keep their canvas keys.
2. **Acceptance** — the answer must be exactly one JSON object: no Markdown fence, prose, summary, change log,
   action/patch envelope or layout (same gate and codes as the dataset pipeline). Nothing is extracted from prose. A
   refused answer is asked for once more past LiteLLM's cache; refused twice → `invalid-output`.
3. **Deterministic fixes**, each recorded on the step: uml_schema's id normalisation (first generated answer only),
   the dependency to an enum an attribute uses (added, or removed when no attribute backs it), and on edit the delete
   cascade (relations and constraints of deleted elements).
4. **Schema + lint** with `uml_schema.lint_usecase` / `lint_class`; size limits (25 classes, 20 use cases, 30 actors
   and use cases). Errors go to up to `AI_MAX_REPAIR_ROUNDS` (2) repair rounds with uml_schema's repair prompt and the
   complete error array.
5. **Apply** — one `POST /internal/docs/{projectId}/apply` (mode `replace`). An edit first checks the diagram is still
   the one the model worked on (`document-changed` otherwise) and that the answer changes it (`no-change` when the
   model gave the diagram back as it was: nothing is written). The collaboration service lints again, takes the
   `before_ai` snapshot, lays out, records the AI batch and computes the change set, which is stored and streamed as
   it is. No model is asked to describe a change.

Failure codes: `invalid-output`, `lint-unrecoverable` (with `lintErrors`), `no-change`, `too-large`, `model-timeout`,
`model-error`, `diagram-not-found`, `document-changed`, `collab-unavailable`, `apply-failed` (collab's issues as
`lintErrors`), `job-timeout`, `interrupted`, `internal`.

Settings (environment): `AI_MODEL_TIMEOUT_S` (180; 300 in compose), `AI_MAX_REPAIR_ROUNDS` (2), `AI_AUTOFIX` (true),
`AI_PIPELINE` (`model`; `stub` walks through the stages without a model), `AI_DAILY_TOKEN_QUOTA`, `REDIS_URL`,
`RABBITMQ_URL`.

The end-to-end stack (`npm run stack:e2e`) puts `infra/mock-llm` behind LiteLLM in place of Ollama: it answers from
`ml/schema/samples/sample_011.json`; `[mock:prose]` in the requirements makes it answer with prose.

## Quota and usage

- **Quota**: tokens in + out of every model call not answered from LiteLLM's cache are added to
  `quota:tokens:{userId}:{yyyyMMdd}` in Redis (Vietnamese day, 48 h TTL). The limit is `quota:limit:{userId}` or
  `AI_DAILY_TOKEN_QUOTA`. A new job is refused with `429 quota-exceeded` (also by the gateway, on the same key); a job
  that runs out half way fails with `quota-exceeded` before its next call. Redis down: requests go through, an error
  is logged.
- **Events** on RabbitMQ exchange `uml.events`: one `usage.recorded` per model call — accepted, repair, rejected,
  too large, timeout, error, cache hit — with requested and answering model (`x-litellm-model-id`), tokens, LiteLLM
  cost, notional cost (`NOTIONAL_PRICE_IN/OUT_PER_MTOK`, Gemini 2.5 Flash by default), latency, outcome; and
  `ai.job.queued|running|succeeded|failed|cancelled` with totals. Publishing never fails a job; every call is also a
  row in `ai.job_steps`.

## PlantUML export

`POST /ai/export/plantuml` renders the live diagram with `uml_schema.plantuml.render` — the dataset's own renderer —
for any project member, viewers included. An incomplete diagram (schema errors) gets `422 invalid-diagram`.

## What is stored (schema `ai`)

`jobs`: the prompt (by default with e-mail addresses, phone numbers and URLs masked, flag `anonymized`; set
`AI_STORE_RAW_PROMPT=true` to keep it as written), its SHA-256, the `PROMPT_VERSION` of the installed `uml_schema`,
status and stage, where an edit's requirements came from, the change set and snapshot id returned on apply, the
diagrams a succeeded job applied (`final_ir`, after repair and fixes; never returned by the API), and the
error. `job_steps`: one row per model call — requested alias and the model that answered, outcome, tokens, latency,
lint errors and fixes, cache hit, LiteLLM cost, fallback. Migrations (Alembic) run at start-up; jobs left unfinished by a previous process
are marked `failed: interrupted`.

## Exporting jobs for analysis

`scripts/export_jobs.py` writes finished jobs (succeeded, failed, cancelled), oldest first, as JSON Lines to a file
you choose:

```bash
# Git Bash, from services/ai, with the stack's Postgres on localhost:5432 (password: AI_DB_PASSWORD in infra/.env)
DATABASE_URL=postgresql://ai_svc:<password>@localhost:5432/uml \
  ../../.venv/Scripts/python scripts/export_jobs.py --since 2026-10-01 --out <path>/jobs.jsonl
```

`--since` (inclusive) and `--until` (exclusive) take `YYYY-MM-DD`, an ISO date-time (UTC unless an offset is given) or
`<days>d`. An existing `--out` is kept unless `--overwrite` is passed; the file appears only when complete.

Each line: `jobId`, times, `task`, `status`, `language`, `targets`, `promptVersion`, `requirementsSource`, the
`prompt`, `promptHash` (SHA-256 of the unmasked prompt), `inputChars`, `userRef`/`projectRef`, `modelRequested`,
`modelsActual`, `finalIr` (`[{diagramId, type, ir}]`, null when nothing was applied), `changeSet` (as collab computed
it), `warnings`, `errorCode`/`error`, `attempts` (per model call: requested and actual model, outcome, lint errors,
fixes, latency, tokens, cache hit, fallback, cost) and `totals`. The list of fields is `REQUIRED_FIELDS` in
`app/analysis/job_export.py`; `exportVersion` changes when it does. There is no summary text: the model writes
diagrams only.

Anonymisation, whatever `AI_STORE_RAW_PROMPT` was: e-mail addresses, URLs, phone numbers and personal names are
masked (`<email>`, `<url>`, `<phone>`, `<name>`) in the prompt and in every free-text value (names, descriptions,
constraint texts, conditions, labels, default values, messages); ids, keys, paths and codes stay exact. Names are
found from evidence — a Vietnamese surname with given names, a title or form of address (`Dr.`, `ông`, `chị`), a
phrase such as `tên là` / `my name is`, a common English first name with a surname — so a name with none of these
(a lone `Lan`) is not caught; `pii.masked` counts what was masked per line. User and project ids are replaced by
HMAC refs keyed with `EXPORT_SALT` (or `--salt`); without one a random key is used and refs differ between exports.

## Running locally

```bash
npm run setup:python                       # from Web/: one venv with uml_schema and this service (editable)
cd services/ai
../../.venv/Scripts/python -m pytest -q    # Git Bash; PowerShell: ..\..\.venv\Scripts\python -m pytest -q
../../.venv/Scripts/python -m ruff check . && ../../.venv/Scripts/python -m ruff format --check .
```

The Postgres test starts a throwaway container and is skipped, with the reason printed (`-rs`), when Docker is not
running. In the stack the service is built by `infra/docker-compose.yml` (`ai`), with `ml/schema` and `ml/prompts`
as extra build contexts.

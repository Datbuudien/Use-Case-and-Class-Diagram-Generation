# AI service

FastAPI service that runs AI jobs on a project — **generate** a use case and a class diagram from requirements, or
**edit** one diagram from an instruction — and reports their progress as server-sent events. Browsers reach it only
through the gateway, under `/api/ai`.

Every model call goes through LiteLLM under the alias `uml-default` (fallback to Gemini is LiteLLM's configuration);
every prompt comes from `uml_schema.prompts`; every answer must be one complete diagram; the collaboration service
writes it and computes what changed.

## API

| Method   | Path                                        | Answer                                                                                                     |
| -------- | ------------------------------------------- | ---------------------------------------------------------------------------------------------------------- |
| `POST`   | `/ai/jobs`                                  | `202 {jobId}` — body `{projectId, task, prompt, language, targets?, diagramId?, review?}`                  |
| `GET`    | `/ai/jobs/{id}`                             | the job, its steps, the `proposal` while in review, the `changeSet` and `snapshotId` once applied          |
| `POST`   | `/ai/jobs/{id}/approve`                     | writes the proposal of a job in review — body `{diagrams?}` (see [Review](#review-before-apply))           |
| `DELETE` | `/ai/jobs/{id}`                             | cancels a queued or running job, or discards a proposal; `409 job-finished` afterwards                     |
| `GET`    | `/ai/jobs?mine=true&projectId=&page=&size=` | the caller's jobs (optionally of one project), newest first, prompt shortened to 120 characters            |
| `GET`    | `/ai/jobs/{id}/events`                      | `text/event-stream`, resumable with `Last-Event-ID`                                                        |
| `POST`   | `/ai/export/plantuml`                       | `{projectId, diagramId, title?, showIds?, legend?}` → PlantUML text (viewer+)                              |
| `POST`   | `/ai/requirements/clarify`                  | `200 {questions}` — body `{projectId, prompt, language}` (see [Requirements writer](#requirements-writer)) |
| `POST`   | `/ai/requirements/draft`                    | `text/event-stream` — body `{projectId, prompt, language, answers?}`                                       |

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
- `review` (default `false`): stop before writing and wait for the user's decision (below). The web app always asks
  for it; API clients and the evaluation scripts leave it out and get the job applied as before.
- Jobs are visible to the account that started them only; anybody else gets `404`.
- Errors are RFC 9457 problem details, like the rest of the platform.

### Events

`queued → generating_usecase → repairing → generating_class → review → applying`, then exactly one of `done`,
`failed` or `cancelled`, after which the stream ends. `review` only comes for a job asked to stop for review and
carries `{changeSet, diagrams, expiresAt}`. `repairing` carries `{step, attempt, lintErrors}`; `failed` carries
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

### Edit messages with several instructions

The fine-tuned edit task was trained on one instruction at a time: "connect Owner to X; remove the line from Y; add
an include from Z" used to make one of the three changes (KI-103). The edit task answers with the whole edited diagram,
so such a message runs as **steps, chained in memory**, before one review and one apply (`app/pipeline/edit_split.py`).

1. **Rule in code** (`looks_multi`, no model call): the message is cut into parts at line breaks, at `;` (and the
   full-width `；`), at a bullet or number opening a line (`- `, `* `, `• `, `+ `, `1. `, `1) `, `(1) `, `a) `) and at a
   parenthesised number inside a line (`2)`, `(2)`). With **at least two parts of two words or more** the message
   may hold several instructions. Full stops and `1. ` inside a line never cut ("at most 5. Then…" stays one part), a
   list of names (`Add classes: Book; Author`) has one part of two words. Anything else is one instruction and costs
   no extra call.
2. **Split** — one call to the requirements writer (alias `uml-writer`, thinking off), the message escaped inside
   `<request>`, answering strict JSON `{"steps": ["…"]}`: 1–5 steps, in the message's language, each self-contained
   (names, not pronouns), exact repeats dropped. A bad answer is asked for once more past LiteLLM's cache; a second bad
   answer, or a failed call, leaves the message as one step. A one-step answer also runs the message as the user wrote
   it. Usage step `edit_split` (always attempt 0: a re-asked answer, not a repair round), charged to the quota like any
   call; the quota is checked before it.
3. **Steps** — step _k_ runs the unchanged edit task (uml_schema's prompt) with the diagram after step _k−1_ (step 1:
   the export) and the step's text as the instruction; acceptance, fixes, lint and repair per step as above. A step
   that gives the diagram back as it was is recorded `unchanged` and the next step works on the same diagram; a step
   that fails stops the chain: the job fails with that step's code, `error.step = {index, total, text}` and a message
   starting `step 2 of 3: …`, and nothing is proposed or written. Steps that change nothing overall end `no-change`.
4. **One review, one apply** of the final diagram: one dry run, one snapshot, one AI batch; `document-changed` is
   checked against the diagram the first step started from.

The job lists the steps as `editSteps: [{index, text, status}]` (`pending | running | changed | unchanged | failed`;
texts stored like the prompt, contacts masked unless `AI_STORE_RAW_PROMPT`); `null` for a one-instruction edit. While
it runs each step announces itself: `generating_usecase|class` (and `repairing`) carry `editStep: {index, total,
text}`; the `review` event carries `editSteps`. `AI_EDIT_SPLIT=false` turns splitting off (every message is one
instruction, as before); `AI_EDIT_SPLIT_TIMEOUT_S` (60) bounds the split call. The job timeout (`job_timeout_s`, 600 s)
covers all steps together.

### Review before apply

A job created with `review: true` runs the same pipeline up to step 5, then asks the collaboration service for a dry
run (`POST /internal/docs/{projectId}/preview`: same body and same checks as `apply`, run on a copy of the document —
nothing is written, no snapshot, no batch) and stops in stage `review` with the change set applying would produce.
The worker is free meanwhile; the proposal (the accepted diagrams, the edit baseline and the change set) is stored on
the job, so it survives a restart of the service.

- `POST /ai/jobs/{id}/approve` writes it, through the same `apply` as any job — an edit still answers
  `document-changed` if somebody changed the diagram since the proposal. `{diagrams: ["usecase"]}` keeps only some of
  the proposed diagrams of a generate; anything not proposed is `400`. Only one approval wins (`409 job-not-in-review`
  for the others and for a job not waiting).
- `DELETE /ai/jobs/{id}` discards it: the job ends `cancelled`, the document is untouched.
- Nobody deciding within `AI_REVIEW_TTL_S` (1 800 s) ends the job `cancelled` with `review-expired`.

Failure codes (with `step` when a step of a split edit failed): `invalid-output`, `lint-unrecoverable` (with
`lintErrors`), `no-change`, `too-large`, `model-timeout`,
`model-error`, `diagram-not-found`, `document-changed`, `collab-unavailable`, `apply-failed` (collab's issues as
`lintErrors`), `job-timeout`, `interrupted`, `internal`.

Settings (environment): `AI_MODEL_TIMEOUT_S` (180; 300 in compose), `AI_MAX_REPAIR_ROUNDS` (2), `AI_AUTOFIX` (true),
`AI_PIPELINE` (`model`; `stub` walks through the stages without a model), `AI_REVIEW_TTL_S` (1 800),
`AI_DAILY_TOKEN_QUOTA`, `REDIS_URL`, `RABBITMQ_URL`; for the requirements writer `AI_WRITER_PROMPT` (`writer-ft-1.0`,
the fine-tuned writer, by default since W15.4; `writer-1.1` or `writer-1.0`) and `AI_WRITER_CHECK` (true), both passed by the compose
file from `infra/.env`; the evaluation scripts switch them per run through a temporary compose override.

The end-to-end stack (`npm run stack:e2e`) puts `infra/mock-llm` behind LiteLLM in place of Ollama: it answers from
`ml/schema/samples/sample_011.json`; `[mock:prose]` in the requirements makes it answer with prose. It splits an
edit message at lines, bullets and `;`, each step keeping its own markers (`[mock:split-bad]`: prose instead of
the steps JSON; `[mock:split-one]`: one step).

## Requirements writer

The fine-tuned model was trained on requirements of 126–414 words; a six-word request leaves it guessing. For a short
request the web app first asks the base Qwen3-8B behind the LiteLLM alias `uml-writer` (`AI_WRITER_ALIAS`), never the
fine-tuned diagram model, for clarifying questions, then a writer for a full requirements text that the user reviews:
by default the fine-tuned writer (`writer-ft-1.0`, alias `uml-writer-ft`, below), chosen by the owner on 2026-12-05
after the three-arm comparison (`docs/measurements/README.md`, "Writer comparison"), or `writer-1.1` on `uml-writer`. Only the approved text becomes the prompt of a generate job; the generate/edit pipeline and its prompts
are untouched.

- `POST /ai/requirements/clarify` `{projectId, prompt, language}` → `200 {questions: [{id, text, suggestions}]}`:
  0–3 questions (ids `q1`…), up to 4 short suggestions each, in the request's language. No questions when the request
  is already specific — and also when the writer's answer is unusable twice (one retry with the refusal shown back)
  or the call fails: clarify never stands between the user and a diagram.
- `POST /ai/requirements/draft` `{projectId, prompt, language, answers?: [{questionId, question, answer}]}` →
  server-sent events: `delta` `{text}` while the text is written, then exactly one of `done`
  `{text, words, model, tokensIn, tokensOut, warnings, promptVersion, check}` or `error` `{code, message}`
  (`invalid-output`, `model-timeout`, `model-error`, `quota-exceeded`, `internal`). `reset` `{reason}` tells the
  client to discard the text shown so far — before the retry of a refused draft, or before the self-check's corrected
  text (`reason: "draft_check"`); `done.text` is the final text. Blank answers are left out.
- The draft has the training shape: `<Role> Workflow:` sections of `* ` bullets, then `Business Rules:` (Vietnamese:
  `Quy trình của <vai trò>:` / `Quy tắc nghiệp vụ:`). Think blocks and a wrapping code fence are removed; an answer
  that is JSON (or empty) is refused and asked for once more, past LiteLLM's cache — a JSON answer is never shown, it
  is recognised from its first characters. Outside 120–400 words the draft is delivered with a `length` warning.
- Same checks as `POST /ai/jobs`, before any model call and before the stream opens: prompt cleaning and the 8 000
  character limit (`400`), editor or owner (`403` / `404`), quota (`429`). Each model call is charged to the quota
  unless cached and announced as `usage.recorded` with step `clarify` / `draft`, `jobId: null` and the writer's model
  (`uml-writer-ollama`), so the stats count it. Neither the request nor the answers are logged at INFO.
- Timeouts: `AI_WRITER_CLARIFY_TIMEOUT_S` (60) and `AI_WRITER_DRAFT_TIMEOUT_S` (180) per call; a client that closes
  the stream cancels the model call. Thinking is turned off per request (`reasoning_effort: none`, the same client
  code as the fine-tuned model) and `/no_think` closes the user turn.
- Prompts: `app/writer/prompts.py`, two draft prompts chosen by `AI_WRITER_PROMPT` (logged at start-up with the
  self-check setting): `writer-1.1` (W15.1, the default until W15.4) and `writer-1.0` (W14, kept byte for byte for comparisons — a
  test pins its SHA-256). User text is escaped inside `<request>` / `<answers>`. The draft prompt shows one example in
  the request's language, taken verbatim from the **train** split of `uml-v1.1.0` (`app/writer/fewshot.json`: source
  id, line, prompt and text SHA-256); the service refuses to start if an example no longer matches its hash, and
  `tests/test_writer_units.py` checks against the dataset (where present — it is not in git) that both ids are
  train-only and their text is in no validation or test record.
- `writer-1.1` is `writer-1.0` plus three rules, worded as the train requirements word these things: each function is
  written once, under the role that does it, and a function two roles share is one bullet naming both ("Staff and
  the owner create bills"); concrete verbs, one bullet per job on one kind of data (no separate track / update /
  manage of the same data); a rule that needs a person to act (approve, reject, grant, confirm, cancel) also has that
  person's action bullet, while rules the system enforces alone stay rules only.
- **Self-check** (`writer-1.1` only, `AI_WRITER_CHECK`, default on): after an accepted draft, one more `uml-writer`
  call gets the draft (and the request, for context) with a checklist of those three faults and answers with the
  corrected draft or the same text. Its answer is not streamed; it is post-checked like a draft — JSON, empty, under
  60 % of the draft's words or under 120 when the draft had more → the first draft stays — and compared line by line,
  spacing ignored. Changed → `reset` `{reason: "draft_check"}` and the corrected text as `delta` events, line by line.
  `done.check` is `{outcome: changed | unchanged | kept-first, reason}` (`reason`: `output.json`, `output.empty`,
  `output.short`, `model-error`, `model-timeout`, `quota-exceeded`), or `null` when no check ran; `done.promptVersion`
  names the prompt; `done.tokensIn/Out` add the check's tokens to the draft's. The check never fails a draft: a failed
  call or a used-up quota keeps the first draft. It is charged and announced like the draft (step `draft_check`), uses
  the draft's timeout and token budget, and a client that closes the stream cancels it too. On the e2e mock it adds
  about 27 ms to a draft (median; `docs/measurements/README.md`, "Writer dev set"); with the real model it is one more
  generation of a whole draft.

- **Fine-tuned writer** (W15.4, `AI_WRITER_PROMPT=writer-ft-1.0`): the draft comes from `uml-writer-qwen3-4b:v1`
  (Qwen3-4B trained on `writer-v1.0.0`, W15.3) behind the alias `uml-writer-ft` (`AI_WRITER_FT_ALIAS`); clarify and
  the edit split stay on `uml-writer`. Its prompt is `ml/prompts/writer_ft.json`, the file training rendered every
  record from, loaded unchanged (`app/writer/ft_prompt.py`; in the image `/app/prompts/writer_ft.json`, copied from
  the `mlprompts` build context, `AI_WRITER_FT_PROMPT_FILE`): its SHA-256 (LF bytes) must be the pinned
  `e0a0c4db…` or the service refuses to start, and it is rendered byte for byte as training did (a test renders the
  1 129 train/validation records of the dataset where it is present). `max_tokens` 896 (the Modelfile's `num_predict`),
  same draft timeout. One attempt and no self-check: the model learned one turn, and a
  greedy re-ask repeats the answer — a JSON or empty answer ends with `invalid-output`. `done.promptVersion` is
  `writer-ft-1.0`, `done.check` `null`, usage events name `uml-writer-ft` / `uml-writer-ft-ollama`. The start-up line
  logs `draft uml-writer-ft prompt writer-ft-1.0 sha256 e0a0c4db9169`.

On the e2e stack the mock behind LiteLLM answers `uml-writer` too (`infra/mock-llm`, markers `[mock:no-questions]`,
`[mock:bad-json]`, `[mock:json-draft]`, `[mock:short-draft]`, `[mock:slow]`; for the self-check, which returns the
draft unchanged by default, `[mock:check-changes]`, `[mock:check-json]`, `[mock:check-short]`), and `uml-writer-ft`
(the fixed text with the request quoted in its last bullet, so every request gets its own text; `[mock:json-draft]`,
`[mock:short-draft]`).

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
diagrams a succeeded job applied (`final_ir`, after repair and fixes; never returned by the API), the steps of a
split edit (`edit_steps`, revision 0009), and the error. `job_steps`: one row per model call (`usecase`, `class`,
`edit`, or `edit_split` for the split of an edit message) — requested alias and the model that answered, outcome, tokens, latency,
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

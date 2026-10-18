# W7 — AI in the product: what the web side now does with the model

The fine-tuned model is wired end to end: the editor asks, `Web/services/ai` builds the prompt and judges the answer,
the collaboration service writes it. Input for W8 (edit quality, job export for analysis) and for the thesis chapters
on the system and on operations.

## Contract with the model (unchanged from training)

- Prompts come only from `uml_schema.prompts` (`PROMPT_VERSION` recorded on every job); `reasoning_effort: "none"`
  on every call, which LiteLLM turns into `think: false` for Ollama and a zero thinking budget for Gemini.
- An answer must be exactly one diagram JSON object (the dataset's output gate, mirrored and tested against
  `ml/data-pipeline/pipeline/validation.py`). Prose, fences, envelopes, summaries, layout: refused, asked once more
  past the cache, then `invalid-output`. Nothing is extracted from prose.
- Repair: up to 2 rounds with `build_repair_messages`, fed `uml_schema.lint_*` output — schema errors included, in the
  lint's own `code: "schema"` form.
- Deterministic fixes, recorded per step: `normalize_generated_ids` (first generated answer only), dependency to an
  enum from its attribute, delete cascade on edit. Edits never renumber ids.
- Edit = whole edited diagram, applied with the export's `idToKey`; requirements from the request, else the
  project's last generate prompt, else the instruction (`requirementsSource`).

## What the user sees

- AI panel (toolbar "AI"): generate (few-shot examples only, targets, replace or new tabs), "Nhờ AI sửa" on the open
  diagram, live progress over SSE, cancel until `applying`, error per code, quota message with its reset time.
- Change messages are built in the browser from the collaboration service's `changeSet` stored in `aiBatches` —
  "Đã thêm class Payment" — so every member sees the same sentences. No model writes a summary.
- "Hoàn tác lần AI" restores the `before_ai` snapshot of that job. PlantUML export uses `uml_schema.plantuml.render`.

## Operations data (thesis §9)

- Every model call → `usage.recorded` on `uml.events` (requested and answering model from `x-litellm-model-id`,
  tokens, cost, notional cost, latency, outcome, cache hit, fallback); every job → `ai.job.*`; also rows in
  `ai.job_steps`. No consumer yet: the stats service must declare `stats.usage` before numbers accumulate.
- Daily token quota per user in Redis, enforced by the AI service and the gateway on the same key.
- `npm run load:ai` measures p50/p95 per job and per call from those events (`Web/docs/measurements/README.md`).
  Real-model figures (8B fine-tuned vs base `qwen3:4b`, Kaggle T4) are still to be taken.

## Testing without the model

`npm run stack:e2e` runs `infra/mock-llm`, an Ollama stand-in answering from `sample_011`; markers in the
instruction choose the edit: none (create), `[mock:rename]`, `[mock:delete]`, `[mock:mixed]`; `[mock:prose]` in the
requirements gives a refused answer. `npm run test:flow` covers generate + CRUD on both kinds, a second browser, the
change messages against the change set, lint, and the undo.

## Open points

- Measure the real models (needs the tunnel); compare with `ml/eval/reports/ft-v1.md` latencies.
- The class step of a generate gets the accepted use case diagram; edit prompts use the live diagram even when it
  has lint errors drawn by hand — W8 should measure how often that makes an edit fail.
- One AI service instance only (progress events are kept in memory).

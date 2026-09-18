# AI-W2 final handoff

## Built
- W2.1: moved the frozen source to installable `uml_schema`; public sample/diagram lint APIs preserve full error parity.
- W2.2: shared layout-free PlantUML renderer and deterministic IR-only prompts for usecase/class/edit/repair.
- W2.3: 3 Draft schemas, Gemini variants, 108 parity fixtures, README and SHA manifest (116 contract files total).
- W2.4: installable `uml-data-pipeline==0.1.0`; 12×3×3 English taxonomy and config-only multi-model registry.
- Added READY/COOLDOWN/EXHAUSTED_TODAY/DISABLED state, 90% quota reserve and deterministic 70/30 Lite routing.
- Error policy: minute 429 defers, daily 429 falls back, 404 disables, 401/403 stops provider, 5xx retries twice.
- Added Google REST and deterministic fake/scripted providers; live credentials are never logged and require rotation marker.
- Added Gemma requirements → few-shot Use Case → Class, repair ≤2, strict JSON/Pydantic/lint/sample/PlantUML gates.
- Added fail-closed split/golden-similarity checks, full attempt hashes/errors/tokens/latency and append-safe idempotent resume.
- Outputs: samples/rejects/attempts JSONL, checkpoint, health snapshot and reproducible distribution/SHA manifest.

## How to run / exact results
- Install: `python -m pip install --no-build-isolation -e "ml/data-pipeline[dev]"` -> success.
- Full tests: `python -B -m pytest ml/schema/tests ml/data-pipeline/tests -q -p no:cacheprovider` -> 157 passed in 7.73s.
- Schema generate/freeze -> 11/11 OK; samples-v1.5 fingerprint remains
  `7e0279f7753642a638155b8e901febf3b7c5a237d6a85e5c09c14e82627445cc`.
- Contract/visualization checks -> 116 contract files OK; 45 artifacts current and valid.
- Fake health -> 10 enabled ready, 5 configured disabled; no network call.
- Fake run `--n 12` -> 12 accepted, 0 rejected/deferred, 36 attempts; rerun -> 12 skipped, no duplicates.
- Fake calls: Gemma 31B 12, Gemini 3.5 Lite 13, Gemini 3.1 Lite 11; fake tokens are in `reports/v0.md`.

## Not done
- No real health/quota snapshot, 50-attempt/model pilot, weight adjustment or up-to-300 real batch.
- `python -B -m pipeline health` was blocked before network: the session requires replacement of the key exposed in chat.
- Consequently no real acceptance, token, latency, throughput or observed-429 metric is claimed; AI-W3 must not start yet.

## Decisions / open questions
- Diagram prompts are composed only from `uml_schema.prompts`; requirements prompt has separate version `1.0.0`.
- RPM/TPM does not immediately spill load; RPD/unavailable/exhausted-5xx may use a compatible fallback.
- Planning quota values are config metadata, never evidence of current quota. Open blocker: user rotates the API key.

## Contract changes for the web track
- W2 public contract is now complete: installable `uml_schema`, lint APIs, four prompt builders and `plantuml.render`.
- Machine contract remains `ml/schema/contract/` with schema 1.2/dataset samples-v1.5; W2.4 changed no Web API/schema.
- `ml/data-pipeline/**` is offline-only and must not be imported or copied into `Web/**`.

## Proposed commits
- `feat(data): add resumable multi-model UML pipeline v0` — pyproject, pipeline modules, model/taxonomy config, ignore rules.
- `test(data): cover routing validation leakage and resume` — `ml/data-pipeline/tests/**`.
- `docs(ai): report and hand off AI week two` — pipeline README, `reports/v0.md`, this handoff.
- `AGENTS.md` status was updated locally; it is excluded from Git by repository policy.

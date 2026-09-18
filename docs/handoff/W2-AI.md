# AI-W2 final handoff

## Built
- W2.1: installable `uml_schema`, frozen samples, sample/diagram lint APIs with parity.
- W2.2: layout-free PlantUML API and deterministic IR-only usecase/class/edit/repair prompts.
- W2.3: 3 Draft schemas, Gemini variants, 108 parity fixtures and SHA manifest (116 files).
- W2.4: English 12×3×3 taxonomy, configurable provider/model registry and resumable generation pipeline.
- Routing implements 90% quota reserve, READY/COOLDOWN/EXHAUSTED_TODAY/DISABLED, retry/fallback and health gates.
- Pipeline is Gemma requirements → manifest-only few-shot Use Case → Class → schema/lint/sample/PlantUML → repair ≤2.
- Added strict output/leakage gates, full attempt hashes/errors/tokens/latency/finish reason and per-stage checkpoints.
- Live findings added hard 45s timeout, 300s failure cooldown, thought filtering and full-sample class-count repair.

## How to run / exact results
- Install: `python -m pip install --no-build-isolation -e "ml/data-pipeline[dev]"`.
- Full tests: `python -B -m pytest ml/schema/tests ml/data-pipeline/tests -q -p no:cacheprovider` → 161 passed.
- Generate/freeze → 11/11 OK; samples-v1.5 fingerprint remains
  `7e0279f7753642a638155b8e901febf3b7c5a237d6a85e5c09c14e82627445cc`.
- Contract/visualization → 116 contract files OK; 45 artifacts valid.
- Live health → 8/8 enabled metadata endpoints HTTP 200; health snapshot is `reports/health-v0.json`.
- Fake run → 12 accepted, 0 rejected, 36 attempts; rerun → 12 skipped.
- Controlled 3.5 Lite artifact → 5 decided: 3 accepted, 2 rejected, 65 calls, 17 stage checkpoints.
- Exact live model/token/latency/error funnel is in `reports/v0.md`.

## Not done
- 3.5 Lite pilot is 5/50; 3.1 Lite pilot is 0/50; weights remain 70/30; 300-record batch not started.
- Live work stopped after 3.6/3.7 returned daily-quota 429 (20 RPD); 2.5 Lite generation returned 404 and is disabled.
- Human semantic review/dedup/risk judge and W3 have not started.

## Decisions / open questions
- Keep the current ignored local key as directed; never log, persist or commit it.
- Metadata health 200 is availability only, not generation-quota proof.
- Resume after daily reset; alter weights only after both 50-record controlled pilots complete.
- Open: whether to retain Gemma as final IR fallback after its two schema-invalid repairs in this pilot.

## Contract changes for the web track
- No schema/Web API change: schema 1.2, samples-v1.5 and all W2 public `uml_schema` APIs remain stable.
- W2.4 outputs are offline data artifacts only; Web must not import `ml/data-pipeline/**`.
- `Web/**` was not edited by the AI track.

## Proposed commits
- `fix(data): harden live routing and resumable stage checkpoints` — pipeline/config code and tests.
- `data(ai): record controlled Gemini 3.5 pilot evidence` — controlled artifact and health snapshot.
- `docs(ai): finalize W2 pipeline report and handoff` — README, `reports/v0.md`, this handoff.
- `AGENTS.md` status was updated locally; repository policy excludes it from Git.

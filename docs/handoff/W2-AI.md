# AI-W2 handoff — updated 2026-09-22 (live pilot incomplete)

## Built
- W2.1: installable `uml_schema`, frozen samples, sample/diagram lint APIs with parity.
- W2.2: layout-free PlantUML API and deterministic IR-only usecase/class/edit/repair prompts.
- W2.3: 3 Draft schemas, Gemini variants, 108 parity fixtures and SHA manifest (116 files).
- W2.4: English 12×3×3 taxonomy, configurable provider/model registry and resumable generation pipeline.
- Routing implements 90% quota reserve, READY/COOLDOWN/EXHAUSTED_TODAY/DISABLED, retry/fallback and health gates.
- Pipeline is Gemma requirements → manifest-only few-shot Use Case → Class → schema/lint/sample/PlantUML → repair ≤2.
- Added strict output/leakage gates, full attempt hashes/errors/tokens/latency/finish reason and per-stage checkpoints.
- Live findings added hard 45s timeout, 300s failure cooldown, thought filtering and full-sample class-count repair.
- Follow-up: persistent single-writer quota state, unique physical-attempt IDs, fast 503/504 fallback, paired requirements,
  optional real PlantUML SVG gate, report CLI and distinct scenario prompts after the first 108 seeds.
- Added shared generation-only `normalize_generated_ids` v1.0.0: conservative relation/constraint prefix repair, strict
  ambiguity rejection, and separate raw/normalized output lineage; edit/repair remain strict.

## How to run / exact results
- Install: `python -m pip install --no-build-isolation -e "ml/data-pipeline[dev]"` → success after approved retry
  (the sandboxed attempt could not write the user Python directory).
- Full tests: `python -B -m pytest ml/schema/tests ml/data-pipeline/tests -q -p no:cacheprovider` → 199 passed.
- Generate/freeze → 11/11 OK; samples-v1.5 fingerprint remains
  `7e0279f7753642a638155b8e901febf3b7c5a237d6a85e5c09c14e82627445cc`.
- Contract/visualization → 116 contract files OK; 45 artifacts valid.
- Latest live health → 8/8 enabled metadata endpoints HTTP 200; snapshot is `reports/health-v0-2026-09-22.json`.
- Fake run → 12 accepted, 0 rejected, 36 attempts; rerun → 12 skipped.
- Controlled 3.5 Lite artifact → 50 requirements prepared; 6/50 decided: 3 accepted, 3 rejected, 125 calls; next deferred by 503.
  Existing 3 accepted samples passed 6/6 real SVG renders; 1 first-pass, 2 repaired. Latest reject: size-mismatch.
- Paired 3.1 Lite → 5 matching requirements, 3/50 decided: 0 accepted, 3 rejected, 1 job deferred; 19 calls.
- Fresh paired 3.1 v2 → 5 requirements, 0 decided after 3 failed provider calls (sandbox ConnectError, real HTTP 503 twice).
- Exact live model/token/latency/error funnel is in `reports/v0.md`.

## Not done
- Both 50-record pilots and the 300-seed batch remain incomplete; weights remain 70/30.
- Strong repair models returned 503/timeout in the latest pilot. The old 3.1 rejects had invalid ID prefixes (`c1`, `r1`,
  `rel1`); raw bodies were not saved, so they cannot be replayed. Historical 3.6/3.7 RPD 429 and 2.5 Lite 404 remain.
- Human semantic review/dedup/risk judge and W3 have not started.

## Decisions / open questions
- Keep the current ignored local key as directed; never log, persist or commit it.
- Metadata health 200 is availability only, not generation-quota proof.
- Keep strict IR gate; raw accepted is not train-clean until judge/dedup/review.
- Chosen: deterministic ID normalization is allowed only for new generation before validation; product/eval must share the
  same helper. It has local tests but no successful post-change live 3.1 response yet, so impact is unmeasured.
- The first 50 taxonomy seeds cover only ~6/12 domains; do not generalize their acceptance rate to all domains.

## Contract changes for the web track
- Additive API: `uml_schema.normalize_generated_ids(kind, diagram)` returns a copied diagram plus ordered changes;
  `ID_NORMALIZER_VERSION=1.0.0`. Call only for newly generated IR, before strict models/lint, identically in inference/eval.
- Schema 1.2, samples-v1.5, prompts and exported JSON contract are unchanged. Web must not import `ml/data-pipeline/**`.
- `Web/**` was not edited by the AI track.

## Proposed commits
- `feat(schema): normalize generated relation and constraint IDs` — `ml/schema/uml_schema/{id_normalization.py,__init__.py}`, `ml/schema/tests/test_id_normalization.py`, schema README.
- `feat(data): record normalized IR lineage` — pipeline generator/validation/storage/reporting, their tests, pipeline README.
- `data(ai): record controlled pilot evidence` — updated 3.5 and new v2 3.1 raw artifacts; review JSONL before committing.
- `docs(ai): update W2 pilot report and handoff` — `ml/data-pipeline/reports/v0.md`, this handoff.
- `AGENTS.md` status updated locally. This agent did not commit, push, branch, stage or edit `Web/**`.

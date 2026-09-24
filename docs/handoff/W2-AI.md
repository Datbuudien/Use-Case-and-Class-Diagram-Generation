# AI-W2 handoff — updated 2026-09-24

## Built
- W2.1: installable `uml_schema`, frozen samples and sample/diagram lint APIs with parity.
- W2.2: layout-free PlantUML API and deterministic IR-only usecase/class/edit/repair prompts.
- W2.3: three Draft schemas, Gemini variants, 108 parity fixtures and SHA manifest (116 files).
- W2.4: taxonomy, health/capability router, quota states, strict gates, resume/checkpoints and audit ledger.
- Added ID normalizer v1.1.0 and generation-only synthetic repair policy v1.0.0; product edit/repair stays strict.
- Preserved paired 3.1/3.5 pilot evidence: 18 matching decisions; raw results remain unchanged.
- Consolidated all corrected outputs into one self-contained reviewed dataset and removed rejected manual Gemini artifacts.
- Removed the manual Gemini prompt packets, prompt exporter/tests, batch workspaces and disposable scratch builders as directed.
- Reviewed/repaired API candidates `sample_100..117`; both-pilot reject `sample_117` was built from its frozen requirement.
- Added candidate manifest for `sample_100..149`: exactly 50 Samples and 100 diagrams, not 150 Samples.
- Manifest status is `candidate-pending-judge-dedup-human-review`; no candidate is labeled train-clean.
- Schema 1.2, samples-v1.5, prompt 1.0.0 and `Web/**` were not changed.

## How to run / exact results
- `python -B -m pytest -q` in `ml/data-pipeline` → 61 passed after removing three obsolete manual-prompt tests.
- `python -B -m pytest -q` in `ml/schema` → 144 passed; combined total 205.
- `python -B ml/schema/generate.py --check` → 11/11 samples OK.
- `python -B ml/schema/freeze_dataset.py --check` → samples-v1.5, 11 samples, fingerprint
  `7e0279f7753642a638155b8e901febf3b7c5a237d6a85e5c09c14e82627445cc`.
- `python -B -m uml_schema.export_contract --check` → 116 files OK.
- `python -B ml/schema/visualize_samples.py --plantuml-jar <temp>/plantuml-1.2026.8.jar --check` → 45 valid.
- `python -B ml/data-pipeline/manual/reviewed-100-149/verify_reviewed.py` →
  50 Samples, 100 diagrams, 421 methods, 894 constraints, PASS.
- Same verifier with `--plantuml-jar <jar>` → 100/100 real diagram renders, PASS.

## Not done
- Judge, cross-judge, embedding/MinHash dedup and sampled human review have not run.
- The candidate 50 therefore cannot enter train/validation yet; AI-W3 must not start.
- Raw paired pilots remain 18/50 decided due historical repair 503/timeouts/quota; this candidate review does not alter metrics.
- The 300-record live batch has not started; the seven-day clean-data target is still 1,500, stretch 2,000.

## Decisions / open questions
- IDs `100..149` are a 50-record namespace; `sample_149` is not evidence of 150 existing samples.
- API pilot outputs stay immutable; rejected manual Gemini outputs were deleted at the human's explicit request.
- Keep 70/30 toward 3.5 until a larger controlled comparison; review results do not retune the router.
- Next gate is judge + dedup + sampled human approval, then version/split the promoted subset.

## Contract changes for the web track
- None. Schema, prompts, public Python APIs and exported contract are unchanged; `Web/**` is untouched.

## Proposed commits
- `feat(data): publish reviewed fifty-sample candidate manifest` — self-contained corrected samples, hashes and verifier.
- `chore(data): remove rejected manual Gemini workflow` — prompts, raw batches, exporter/tests and scratch builders.
- `test(data): guard reviewed candidate dataset` — deterministic 50-sample verification gate.
- `docs(ai): record W2 candidate review status` — AGENTS status and consolidated handoff.
- This agent did not commit, push, branch or stage files.

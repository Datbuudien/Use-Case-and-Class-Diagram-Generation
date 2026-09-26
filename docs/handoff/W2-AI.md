# AI-W2 handoff — remediation update 2026-09-26

## Built
- W2.1-W2.3 remain complete: schema package, frozen golden samples, prompts, PlantUML API and contract.
- Preserved candidate-v1/evidence as audit history after `W2.4-CLAUDE-REVIEW.md` returned FAIL.
- Added candidate-v2: 50 source-hashed repairs, unchanged requirements, normalized domains and repair ledger.
- Added deterministic risk scoring and generated fail-closed adjudication; no hand-built roll-up is trusted.
- Judge now stores raw responses, timestamps and invocation history; output budget is 8,192 for hidden thinking.
- Fallback requires a real unresolved strong attempt; request-specific HTTP 400 no longer disables a model.
- Dedup v1.2 makes cosine >0.92 a human-review queue; only exact/Jaccard >=0.90 is auto-duplicate.

## How to run / actual results
- `python -B -m pytest ml/data-pipeline/tests -q` -> 75 passed.
- `python -B -m pytest ml/schema/tests -q -p no:cacheprovider` -> 144 passed.
- Generate/freeze/export checks -> OK; samples-v1.5 fingerprint `7e0279f7...45cc`; 116 contract files.
- Golden visualization with pinned PlantUML 1.2026.8 -> 45 artifacts current and valid.
- `repair_reviewed_v2.py --check` -> 50/50, manifest `0ed83fba...b62`, requirements changed 0.
- `verify_reviewed_v2.py --plantuml-jar <jar>` -> 50 samples, 100 diagrams/renders, 432 methods,
  887 constraints, PASS.
- Final Lite screens: 3.5 = 50 accept/0 reject; 3.1 = 22 accept/28 reject; no response failures.
- Risk: 50/50 strong-required. Strong: 2 accepted then all endpoints HTTP 503; fallback: 1 accepted.
- Generated adjudication: 3 accepted, 0 rejected, 47 unresolved. Dedup correctly refuses promotion.

## Not done
- Resume Strong Flash for 47 unresolved; fallback only after each unresolved strong attempt.
- Dedup v1.2, human decisions on pairs 114/117 and 128/131, human approval and dataset versioning.
- Paired pilots remain 18/50/model; 300-seed batch and AI-W3 have not started.

## Decisions / open questions
- V1 evidence is reproducible but superseded; it must never adjudicate v2.
- 3.5 Lite is non-discriminating; 3.1 critiques are signals, not automatic truth; risky data needs strong review.
- Current v2 is canonical/render-clean and agent-reviewed, but is not train-clean while 47 are unresolved.
- Open human decision: retain both uncertain similarity pairs as size variants, or drop one from each pair.

## Contract changes for the web track
- None. Schema v1.2, prompt APIs, PlantUML API and exported contract are unchanged; `Web/**` untouched.

## Proposed commits
- `fix(data): repair reviewed UML candidates with immutable lineage` — candidate-v2, verifier, ledger/status.
- `feat(data): add fail-closed risk and adjudication gates` — judge/router/risk/adjudication/CLI.
- `fix(data): queue semantic dedup matches for human review` — dedup v1.2 config/code/tests.
- `test(data): cover risk adjudication repair drift and routing` — 75-test pipeline suite.
- `docs(ai): record W2.4 audit remediation and remaining blockers` — AGENTS, README, reports, handoff.

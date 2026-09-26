# Reviewed candidate set `sample_100..149`

## Scope and exact count

The numeric IDs start at 100. Therefore `sample_100..149` is **50 samples**, not 150 samples. The manifest intentionally records `count: 50`.

- `sample_100..117`: 18 paired-pilot requirements reviewed and repaired under `accepted/`.
- `sample_118..149`: 32 corrected candidates copied into the self-contained `accepted/` directory.
- Final candidate manifest: 50/50 Samples, 100 diagrams.

## Corrections to API pilot candidates

- Enforced taxonomy ranges for both Use Case and Class counts.
- Restored missing explicit concepts such as Inventory, price audit, shipping/payment data, CustomerProfile, CheckingAccount, UserSession, repayment schedule, failure notification and overdraft protection.
- Restored omitted failure paths, authorization, uniqueness, state-transition and atomicity rules.
- Added class behavior where accepted pilot output had no methods.
- Built `sample_117` from its immutable requirement after both paired pilots ended in terminal rejection.
- Preserved API source runs/hashes for `sample_100..117` in `ledger.jsonl`; source pilot files were not modified.
- Removed rejected manual Gemini outputs, manual prompt packets and agent batch workspaces after consolidating the corrected data.

## Verified result

```powershell
python -B ml/data-pipeline/manual/reviewed-100-149/verify_reviewed.py
# samples=50 diagrams=100 rendered=0 methods=421 constraints=894 PASS

python -B ml/data-pipeline/manual/reviewed-100-149/verify_reviewed.py --plantuml-jar "$env:TEMP\plantuml-1.2026.8.jar"
# samples=50 diagrams=100 rendered=100 methods=421 constraints=894 PASS
```

The verifier checks exact file hashes, immutable requirements, taxonomy metadata/ranges, required business concepts/workflows, actor usage, strict canonical parsing, full-sample validation, ledger/attempt parity and optional real PlantUML rendering.

## Judge, dedup and promotion status

> Superseded after independent review on 2026-09-26. The evidence below is authentic and reproducible, but it is not a valid
> promotion signal: the primary Lite judge was non-discriminating, strong routing was incomplete, the roll-up was assembled by
> hand, and semantic defects remained. The source files and evidence are preserved unchanged for audit history. Current corrected
> candidates and fail-closed evidence live in `../reviewed-100-149-v2/`.

The Lite screen produced 50/50 verdicts: 43 accepted and 7 rejected by Gemini 3.1 Flash-Lite. A pinned Gemini 3.5
Flash-Lite cross-judge accepted all seven rejected IDs. Strong Flash later accepted `sample_101` and `sample_122` despite
repeated HTTP 503 high-demand responses; the configured strict-JSON Gemma fallback accepted the remaining five. Final
adjudication is therefore 50 accepted, 0 rejected and 0 unresolved. Exact evidence and the fail-closed interpretation are in
`judge-v1/`, `judge-cross-v1/`, `judge-strong-v1/`, `judge-fallback-v1/` and `adjudication.json`.

The live dedup gate used `gemini-embedding-2` (3,072 dimensions) and compared all 1,225 pairs. The first batch request received
an RPM 429 with a 39-second retry delay; the honored retry succeeded. Cosine `> 0.92` identified 22 same-domain candidate pairs,
but none had the independent MinHash/Jaccard confirmation required for deletion. This avoids collapsing intentionally different
sizes, workflows and styles: the final selection keeps 50 and removes 0. Exact vectors, pair scores, provider attempts and hashes
are under `dedup-v1/`; no source candidate was changed or deleted.

Status remains historical `candidate-pending-judge-dedup-human-review`. These 50 v1 files are not train-clean, their old final
adjudication must not be reused for v2, and they do not satisfy a separate 150-record evaluation-set target.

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

## Promotion status

Status is deliberately `candidate-pending-judge-dedup-human-review`. These 50 files are not yet called train-clean and do not satisfy a separate 150-record evaluation-set target.

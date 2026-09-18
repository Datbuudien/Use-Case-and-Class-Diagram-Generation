# UML synthetic-data pipeline v0

This package builds English requirements and canonical UML IR through a resumable, auditable multi-model router. It never changes
the frozen golden samples. Diagram prompts come only from `uml_schema.prompts`; accepted model output is strict IR JSON.

## Install and offline verification

```powershell
python -m pip install --no-build-isolation -e "ml/schema[dev]"
python -m pip install --no-build-isolation -e "ml/data-pipeline[dev]"
python -B -m pytest ml/data-pipeline/tests -q -p no:cacheprovider
python -B -m pipeline generate --n 12 --out ml/data-pipeline/datasets/raw/dry-run --fake
```

The fake provider is deterministic and exercises routing, prompt composition, strict validation, PlantUML source generation,
attempt lineage, manifests, checkpoints and idempotent resume without a network call.

## Live operation

Live calls read `GEMINI_API_KEY` from the environment or an ignored `.env.gemini.local` file. The key is sent only in the
`x-goog-api-key` header and is never printed, persisted in pipeline artifacts or committed.

```powershell
python -B -m pipeline health
python -B -m pipeline generate --n 300 --out ml/data-pipeline/datasets/raw/v0
```

For controlled live pilots, keep each output directory separate and force exactly one structured model:

```powershell
python -B -m pipeline generate --n 50 --structured-model gemini-3.5-flash-lite --out ml/data-pipeline/datasets/raw/pilot-3.5
python -B -m pipeline generate --n 50 --structured-model gemini-3.1-flash-lite --out ml/data-pipeline/datasets/raw/pilot-3.1
```

Live generation waits through minute-level cooldowns while retaining one complete ordered attempt ledger. Daily exhaustion still
stops or falls back according to the role configuration. Requirements, Use Case, Class and final-repair stages are checkpointed,
so an interrupted job resumes without repeating completed provider calls.

Model ids, roles, capabilities, planning quotas and fallback priority live in `config/models.yaml`. Dashboard limits are planning
inputs; health/probe results and observed errors are the run evidence. RPM/TPM cooldown stops the current job for later resume;
daily exhaustion, 404 and exhausted 5xx retries may move to the next compatible model.

Outputs are `samples.jsonl`, `rejects.jsonl`, `attempts.jsonl`, `stages.jsonl`, `checkpoint.json` and `manifest.json`. Every write is
idempotent by stable id. Only accepted sample records may proceed to later clean/train stages. The current live measurements and
quota blockers are recorded in `reports/v0.md`.

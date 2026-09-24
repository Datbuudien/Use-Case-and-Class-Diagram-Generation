# UML synthetic-data pipeline v0

This package builds English requirements and canonical UML IR through a resumable, auditable multi-model router. It never changes
the frozen golden samples. Diagram prompts come only from `uml_schema.prompts`; accepted model output is strict IR JSON. For
new diagram generation, it applies the shared `uml_schema.normalize_generated_ids` helper before schema/lint. The same helper
is applied to repair responses only when their parent is a newly generated synthetic draft. It repairs only unambiguous
relation/constraint IDs, not entity IDs or semantic errors. Product edit/repair of existing user diagrams remains strict.
This offline-only acceptance policy is versioned as `GENERATION_REPAIR_NORMALIZATION_VERSION = "1.0.0"` in run manifests.

## Install and offline verification

```powershell
python -m pip install --no-build-isolation -e "ml/schema[dev]"
python -m pip install --no-build-isolation -e "ml/data-pipeline[dev]"
python -B -m pytest ml/data-pipeline/tests -q -p no:cacheprovider
python -B -m pipeline generate --n 12 --out ml/data-pipeline/datasets/raw/dry-run --fake
```

The fake provider is deterministic and exercises routing, prompt composition, strict validation, PlantUML source generation,
attempt lineage, manifests, checkpoints and idempotent resume without a network call. Pass `--plantuml-jar <path>` to also
render each Use Case/Class diagram to SVG as a syntax gate; a missing or failed JAR stops/rejects the run.

## Reviewed 50-sample candidate set

`manual/reviewed-100-149/manifest.json` indexes exactly 50 self-contained corrected candidates in its local `accepted/`
directory. The IDs begin at 100, so this range is not 150 samples. Rejected manual Gemini outputs and their prompt machinery
were deliberately removed after the corrected files were consolidated. Verify all 50 Samples and 100 diagrams with:

```powershell
python -B manual/reviewed-100-149/verify_reviewed.py
python -B manual/reviewed-100-149/verify_reviewed.py --plantuml-jar "$env:TEMP\plantuml-1.2026.8.jar"
```

The manifest intentionally remains `candidate-pending-judge-dedup-human-review`; it is not a train-clean dataset version.

## Live operation

Live calls read `GEMINI_API_KEY` from the environment or an ignored `.env.gemini.local` file. The key is sent only in the
`x-goog-api-key` header and is never printed, persisted in pipeline artifacts or committed.

```powershell
python -B -m pipeline health
python -B -m pipeline generate --n 300 --out ml/data-pipeline/datasets/raw/v0 --plantuml-jar <path-to-plantuml.jar>
```

For controlled live pilots, keep each output directory separate and force exactly one structured model:

```powershell
python -B -m pipeline generate --n 50 --structured-model gemini-3.5-flash-lite --out ml/data-pipeline/datasets/raw/pilot-3.5 --plantuml-jar <path-to-plantuml.jar>
python -B -m pipeline generate --n 50 --structured-model gemini-3.1-flash-lite --requirements-from ml/data-pipeline/datasets/raw/pilot-3.5 --out ml/data-pipeline/datasets/raw/pilot-3.1 --plantuml-jar <path-to-plantuml.jar>
```

Run the pilots sequentially: `--requirements-from` requires all 50 source requirements stages and preflights them before
any model call, so both Lite models see exactly the same inputs. The live CLI uses one ignored shared quota checkpoint at
`datasets/raw/.provider-state.json` across output directories; `--quota-state` can override it. This state contains no key or
prompt content. Do not run separate live CLI processes concurrently against the same quota file. The 90% limits are based on
configured planning values plus observed local usage, not an API-provided live quota reading.
For a large paired pilot, first run `generate --requirements-only --n 50 --out <first-pilot-dir>`; it prepares the common
requirements bank without spending any IR-model calls. Run the two model pilots in alternating `--n 10`, `--n 20`, ...
increments if strong-repair quota is tight. `--n` is a count of scheduled seeds, **not** a promise of that many accepted samples.
`python -B -m pipeline report --dir <pilot-dir> --brief` recomputes the decided/first-pass/repaired funnel, model calls,
tokens, latency and paired-input fingerprint from JSONL without contacting Google.

Live generation waits through minute-level cooldowns while retaining one complete ordered attempt ledger. Daily exhaustion still
stops or falls back according to the role configuration. Requirements, Use Case, Class and final-repair stages are checkpointed,
so an interrupted job resumes without repeating completed provider calls.

Model ids, roles, capabilities, planning quotas and fallback priority live in `config/models.yaml`. Dashboard limits are planning
inputs; health/probe results and observed errors are the run evidence. RPM/TPM cooldown stops the current job for later resume;
daily exhaustion, 404 and exhausted 5xx retries may move to the next compatible model.

Outputs are `samples.jsonl`, `rejects.jsonl`, `attempts.jsonl`, `normalizations.jsonl` (only if used), `stages.jsonl`,
`checkpoint.json` and `manifest.json`. Normalization records keep raw model text, canonicalized diagram, ordered ID changes,
version and both hashes outside the IR/training target. Jobs and
stages are idempotent by stable id; physical API attempts have unique ids so resumed calls remain in the ledger. Raw accepted
samples are schema/lint/PlantUML-clean only, **not yet semantic-clean training data**. Judge, dedup and human review are later
gates. The current live measurements and quota blockers are recorded in `reports/v0.md`.

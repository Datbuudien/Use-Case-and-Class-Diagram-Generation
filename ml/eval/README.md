# uml_eval — evaluation of generated UML IR

Scores model output against gold diagrams (PLAN §9.1) and implements the GoldenUML protocol of Calamo, Mecella and
Snoeck, "Generating UML class diagrams as conceptual models through large language models" (SoSyM, 2026).

## Metrics

| Group | Metric |
|---|---|
| Format | JSON valid rate, lint pass rate |
| Entities | P/R/F1 for actors, use cases, classes, enums (normalised names, greedy fuzzy match ≥ 0.85, optional semantic matcher capped at the number of predictions) |
| Class detail | attribute F1 (name; name + type), method F1, on matched classes |
| Relations | use case and class relation F1, typed `(from, to, type)` and untyped |
| GoldenUML protocol | class F1, attribute F1 on `(class, attribute)` pairs, association F1, 5-point multiplicity score per association (1 for the association + 1 per correct lower/upper bound of each end), generalization F1 |

`id` attributes are ignored by the GoldenUML protocol (gold models omit identifiers).

## Suites

- `test_seed`: the 8 frozen golden test samples. `few_shot` samples are demonstrations only.
- `dir`: any directory of IR samples, e.g. the released test split.
- `goldenuml`: 45 human-made cases (GPL-3.0). The data is cloned from a pinned commit into a cache outside this
  repository and is never committed or used for training. Its repository also stores the raw outputs of the 21 LLMs
  of the study, so the published baselines can be re-scored with this exact scorer for a like-for-like table.

## Baselines

`--shots 0|2` builds prompts with the training builders of `uml_schema.prompts`; k-shot inserts k demonstration
exchanges from the few-shot golden samples. Two-step generation (use case, then class) as in the product.

## Product jobs

`product-import` turns an export of the product's finished AI jobs (`Web/services/ai/scripts/export_jobs.py`) into
frozen analysis input under `product/imports/<importId>/` (git-ignored: it holds masked user prompts):

- `jobs.jsonl`: one normalised row per job, with `origin` (real model, end-to-end mock, test double, stub), gold match
  (prompt hash of a golden/released requirements text, or a released edit instruction) and gold scores, and the
  classification axes `category`, `phase`, `crud`, `requestedCrud`, `lintCode` plus non-exclusive `tags`;
- `quarantine.jsonl`: line number, SHA-256 and reasons of each malformed line or line that fails the PII check — never
  the line itself;
- `manifest.json`, `summary.md`: counts per axis, overall and per origin.

Lines = blank + quarantined + processed, and every axis adds up to processed, or nothing is written. The import id hashes
the export bytes, the rules version and the gold; importing again is a byte-for-byte check (`unchanged`), never a
rewrite. Rules are in `uml_eval/product_classify.py`; a rule change bumps `RULES_VERSION`.

```
py -m uml_eval product-import --export product/exports/jobs.jsonl --expect-jobs <count printed by export_jobs.py>
```

`decide-v3` turns one import into the v3 decision record (`uml_eval/product_decision.py`). Only real-model jobs count:
- **Fallback rate:** jobs answered by the fallback model, over real-model jobs.
- **Lint pass before/after repair:** the W3 `lintClean` of each step's first/last answer. The service lints after its
  deterministic fixes, so each recorded fix is mapped back to the fault it repaired; the service's own view is reported
  beside it.
- **Edit change-set checks**, and the W3 generation metrics for jobs that match gold and stored their final IR.
- **Failure families**, each with its count, denominator, export lines and targeted-data or runtime action.

The gate requires v3 if the fallback rate is above 10 % or lint pass before repair is below 85 %, compared as exact
fractions. The record has no timestamp; `--check` regenerates it and compares bytes.

```
py -m uml_eval decide-v3 --import product/imports/<importId> --out reports/w8-v3-decision.json [--check]
```

## Final model decision (W8)

`decide-model` (`uml_eval/model_decision.py`) compares the demo model with a new fine-tune on two pieces of evidence,
each produced for both models under one configuration:
- **test split:** both models' predictions from one Kaggle session (`ml/finetune/kaggle_eval_uml_v1_2.ipynb`), scored
  here with `score-release`;
- **product failure slice:** the 11 requirement texts + 1 edit of `Web/e2e/load/ai-latency.ts`, replayed through the
  running platform for each model in turn (`kaggle_serve_v1_v3.ipynb` serves both tags on one T4), exported and
  imported like any product export, and read with the v3 gate's definitions.

The candidate replaces the incumbent only if every check passes (thresholds fixed on 2026-10-20, before the candidate
existed): no more extra-text/non-JSON answers, no fewer schema-valid or lint-clean test records, no headline micro-F1
down by more than 2 points; on the replay, at least 3 more steps clean before repair than the incumbent (paired by
requirement text and step), fallback not higher and ≤ 10 %, no fewer succeeded jobs, no more unrequested deletes,
job p50 and tokens per job ≤ 1.25 × the incumbent's. Replays with a cache hit, with different prompts, or identical
predictions stop the decision. The record has no timestamp; `--check` compares bytes.

```
py -m uml_eval decide-model --release ../data-pipeline/datasets/uml-v1.2.0 \
    --incumbent v1=runs/v3/preds-ft-v1.jsonl --candidate v3=runs/v3/preds-ft-v3.jsonl \
    --incumbent-product product/imports/<v1 replay> --candidate-product product/imports/<v3 replay> \
    --out reports/w8-model-decision.json [--check]
```

## Commands

```
py -m uml_eval goldenuml-fetch --cache %TEMP%\uml-eval-cache
py -m uml_eval predict --suite test_seed --base-url http://localhost:11434/v1 --model qwen3:8b --shots 2 --out preds.jsonl
py -m uml_eval score --suite test_seed --pred preds.jsonl --out report.json
py -m pytest -q tests
```

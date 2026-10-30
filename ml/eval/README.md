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

## Ablation matrix (W10)

The protocol, runs and cells are frozen in `ml/finetune/configs/w10/` before any GPU is spent; the readable view is
`reports/w10-matrix.md` (generated, `--check` compares bytes). `uml_eval/ablation.py` holds the checks and the scoring,
`uml_eval/ablation_runner.py` the Ollama runs (stored prompts, one-/two-stage generation, repair loop).

- **Cells:** each compares two runs that differ in exactly one factor (`baseModel`, `trainSet`, `trainSeed`, `weights`,
  `runtime`, `generation`, `repairRounds`, `scope`); training cells also state their budget rule (same, same epochs or
  same steps). `validate` refuses a cell whose arms differ in anything else.
- **Frozen:** test.jsonl and test-row hashes, PROMPT_VERSION, the scorer and lint source hashes, seeds, the v1 recipe,
  two decoding configs (HF worker, Ollama), the 500-record subset (rebuilt and compared on every `validate`).
- **Estimates:** every work item stores its sessions and hours; `validate` recomputes them from the measured rates in
  `protocol.json` (`budget.basis` says which are measured and which assumed), caps a session at 3 h and a week at the
  Kaggle quota minus a reserve.
- **Results:** `score` writes a `w10-result/1` record (`ml/finetune/configs/w10/result.schema.json`) with overall, task,
  language, domain (golden / seen / unseen; edit and repair records inherit their source's) and task × slice metrics,
  before-repair slices for repair runs, and resources; `check-result` verifies it against the protocol and its run.
- **Kaggle:** `kaggle_w10_ollama.ipynb` (`RUN` = one Ollama run; code from `ablation bundle`) and
  `kaggle_w10_f16_gguf.ipynb` (the F16 arm and its re-quantisation check).

```
py -m uml_eval ablation validate
py -m uml_eval ablation plan --check
py -m uml_eval ablation subset --train-set v1.1-n500 --out %TEMP%\w10\uml-v1-1-0-n500
py -m uml_eval ablation bundle --out %TEMP%\w10\uml-w10-code.zip
py -m uml_eval ablation score --run <id> --pred <raw-0.jsonl> [--pred <raw-1.jsonl>] --gpu-hours <h> --out <result.json>
py -m uml_eval ablation check-result <result.json>
```

## GoldenUML for v1 (AI-W5.4b)

`uml_eval/goldenuml_v1.py` runs the v1 fine-tune and the base model 0-shot on the 45 GoldenUML cases and scores them
with the authors' protocol; the readable result is `reports/goldenuml-v1.md`, generated from the raw runs in
`runs/goldenuml-v1/` (git-ignored) through the snapshot `reports/goldenuml-v1/scores.json`.

- **Prompts:** the class prompt of PROMPT_VERSION 1.2.0 with the W10 one-stage use case placeholder, for every model.
- **Scorer:** `uml_eval/goldenuml_protocol.py` implements the deterministic path of the authors' `src/eval.py`
  (their grammar, clean-up, matching and weighting, quirks included). Their code is GPL-3.0 and is neither copied
  nor run. `report` checks the implementation against the authors' published per-case CSV by rescoring the study's
  stored outputs of 21 LLMs, which also gives the like-for-like baseline table. Our IR answers are rendered as
  PlantUML (`render_ir`) before scoring. Class F1 is exact-match: the published one uses a gpt-4o-mini matcher.
- `metrics.score_class_view` (above) is an in-house view, not the authors' protocol: it scores associations only,
  matches names fuzzily and skips `id` attributes. Use `goldenuml_v1` for any comparison with the study.
- **Needs** `requirements-goldenuml.txt` and WordNet 3.0 in `<cache>/nltk_data`
  (`py -c "import nltk; nltk.download('wordnet', download_dir=r'%TEMP%\uml-eval-cache\nltk_data')"`).

```
py -m uml_eval goldenuml-fetch --cache %TEMP%\uml-eval-cache
py -m uml_eval.goldenuml_v1 prompts             # Kaggle input: runs/goldenuml-v1/kaggle-input/
py -m uml_eval.goldenuml_v1 notebook [--check]  # ml/finetune/kaggle_goldenuml_v1.ipynb
py -m uml_eval.goldenuml_v1 report [--check | --snapshots-only] [--fresh]
```

## Reference model through agy (AI-W3.3b)

`uml_eval/reference_agy.py` runs a commercial model on the 151 test records next to base 0/2-shot and v1; the
readable result is `reports/reference-agy.md`, rendered from the snapshot `reports/reference-agy/scores.json`. There is
no API key: the model is the data pipeline's worker (`gemini-3.8-flash-high`, effort `high`) called through agy, the
Antigravity CLI, in print mode.

- **Prompt:** the stored `messages[:-1]` of `test.jsonl`, unchanged. agy has no system role, so system and user
  content go in one user turn (`system + "\n\n" + user`) as a stream-json event on stdin.
- **One attempt, no repair:** the first answer agy returns is final. Calls without an answer are retried: quota or rate
  limit parks the run (`park.json`, exit 75; `--wait` sleeps until agy's announced reset) and never counts against a
  record; other failures count, and after 3 the record is written as unanswered and scored as not answered.
- **Process tree:** a timeout kills agy's whole process tree (`taskkill /T`), as killing cmd.exe alone leaves agy
  holding the pipes. agy can also stay alive after writing its `result` event (seen while it self-updated); the
  result is complete, so the tree is killed 30 s later and the answer kept, flagged `killedAfterResult`.
- **Isolation:** a new empty workspace per call under `%TEMP%`, `--sandbox`, no global rules, MCP servers or plugins
  (`env` checks them). agy's built-in agent tools cannot be switched off, so every step type is recorded.
- **Trace:** `runs/reference-agy/<model>/` (git-ignored) keeps every call, agy's raw stdout and one answer row per
  record with the sha256 of the stored messages, of the stdin bytes and of the raw stdout; `report` re-checks them.
- **Caveat:** the reference model also wrote the training data and the synthetic test sources (student vs teacher);
  the `golden` domain is the independent comparison. The stored prompts do not spell out the IR's id patterns
  (`a1`, `uc1`, `c1`…) or type grammar (`String`, `List<X>`), so the report splits schema failures by cause and puts
  attribute F1 by name next to typed attribute F1.

```
py -m uml_eval.reference_agy env                     # isolation checks, no model call
py -m uml_eval.reference_agy run --wait [--jobs N]   # resumable
py -m uml_eval.reference_agy status
py -m uml_eval.reference_agy report [--check | --snapshots-only]
```

## Commands

```
py -m uml_eval goldenuml-fetch --cache %TEMP%\uml-eval-cache
py -m uml_eval predict --suite test_seed --base-url http://localhost:11434/v1 --model qwen3:8b --shots 2 --out preds.jsonl
py -m uml_eval score --suite test_seed --pred preds.jsonl --out report.json
py -m pytest -q tests
```

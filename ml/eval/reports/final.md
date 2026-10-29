# W10 final results — ablation matrix, protocol 1.0.0

**State (2026-10-29):** 6 of the 7 frozen cells have numbers (C1 size, C2 data, C3 quantisation, C4 stages, C5 repair,
C7 seed). **C6 (augmentation) is missing** because its training data does not exist. Nine runs are scored, and every
one passes `ablation check-result`. The matrix,
protocol and run configs are frozen in [`ml/finetune/configs/w10/`](../../finetune/configs/w10/); the readable plan is
[`w10-matrix.md`](w10-matrix.md).

## How to read this report

- **Generated tables.** Every table below sits between `<!-- final:begin … -->` / `<!-- final:end … -->` markers and
  is written by [`final_tables.py`](final_tables.py). The prose around them is written by hand and only quotes
  numbers that appear in a table.
- **Links.**
  - A run column header links to that run's result record: [`final/runs/<run>.json`](final/runs/), the frozen
    scorer's output rescored from the raw predictions.
  - The `Source key` column gives the JSON path of each number inside that record.
  - Each cell's first line links to the two frozen run configs and to the raw run folder.
  - Raw folders (`ml/eval/runs/w10/<run>/`: predictions, Ollama and predict logs, session records, Kaggle output
    zips) are git-ignored: test predictions stay off GitHub ([`../.gitignore`](../.gitignore)). Those links resolve
    only on the analysis machine.
- **Δ = treatment − baseline**, in the matrix's direction. For C2 the treatment is the larger data set, so a positive
  Δ favours more data.
- **95 % CI of Δ** is a paired percentile bootstrap over test records: 10,000 resamples with seed 3407, and both arms
  resampled on the same lines. It covers only the uncertainty from *which test records were drawn*. It does not
  cover training-seed variance (only C7 measures it, once: see the C7 noise-floor table) or decoding
  nondeterminism (§5).
- **No causal claims beyond the controlled comparison.** Each cell changes exactly one factor (`ablation validate`
  enforces it). A difference is read as the effect of that factor *for these two arms, this test set and one
  training seed*. The protocol sets no pass/fail threshold (`metrics.decisionRule`).
- **Post-hoc rows are labelled as such.** These are the "without line 101" and "without records cut in either arm"
  rows. They are sensitivity checks chosen after seeing the data, not frozen metrics.

**Recompute** (in `ml/eval`):

```
py reports/final_tables.py --check                    # needs the git-ignored runs; rescoring + every check below
py reports/final_tables.py --check --snapshots-only   # a clone without the runs: re-renders from reports/final/
py reports/final_tables.py                            # rewrite reports/final/*.json and the tables here
```

`--check` makes these checks:
- it rescores every run from its raw prediction files with the frozen `uml_eval.ablation.score`;
- it requires the result to equal `runs/w10/<run>/result.json` field for field (prediction paths aside);
- it requires every prediction file to have the sha256 that result names, and runs `check_result`;
- it re-aggregates every slice from per-record rows;
- it recomputes the dataset and frozen-code hashes;
- it requires every table here, and every snapshot in [`final/`](final/), to be byte-identical to the recomputation.

Last run 2026-10-29: `9 scored runs, 6 cells, raw rescoring done -> OK`.

## 1. Runs

Frozen controls shared by every run ([`protocol.json`](../../finetune/configs/w10/protocol.json)):
- test suite: 151 records (use case 44, class 44, edit 41, repair 22);
- PROMPT_VERSION 1.2.0, schemaVersion 1.2;
- seeds: training seed 3407 (LoRA `random_state` + data order), subset seed `w10-n500`, Ollama `options.seed` 3407,
  and repeat seed 3408 (C7);
- `hf-greedy` decoding is greedy, so it uses no seed;
- the v1 training recipe, unchanged.

The table gives each run's factors and versions, read from its result record.

<!-- final:begin runs -->
| Run | Cells | Base · data · train seed | Weights · runtime · generation · repair · scope | Decoding (seed) | PROMPT_VERSION · protocol | Records · unanswered | State |
|---|---|---|---|---|---|---|---|
| [`w10-8b-n500-nf4`](final/runs/w10-8b-n500-nf4.json) [config](../../finetune/configs/w10/runs/w10-8b-n500-nf4.json) | C1 base, C2 base, C6 base, C7 base | qwen3-8b · v1.1-n500 · 3407 | nf4-lora · hf-worker · stored · 0 · all | `hf-greedy` (greedy, no seed) | 1.2.0 · 1.0.0 | 151 · 0 | scored, check-result OK |
| [`w10-4b-n500-nf4`](final/runs/w10-4b-n500-nf4.json) [config](../../finetune/configs/w10/runs/w10-4b-n500-nf4.json) | C1 treat | qwen3-4b · v1.1-n500 · 3407 | nf4-lora · hf-worker · stored · 0 · all | `hf-greedy` (greedy, no seed) | 1.2.0 · 1.0.0 | 151 · 0 | scored, check-result OK |
| [`w10-8b-all-nf4`](final/runs/w10-8b-all-nf4.json) [config](../../finetune/configs/w10/runs/w10-8b-all-nf4.json) | C2 treat | qwen3-8b · v1.1-all · 3407 | nf4-lora · hf-worker · stored · 0 · all | `hf-greedy` (greedy, no seed) | 1.2.0 · 1.0.0 | 151 · 0 | scored, check-result OK |
| [`w10-8b-all-f16`](final/runs/w10-8b-all-f16.json) [config](../../finetune/configs/w10/runs/w10-8b-all-f16.json) | C3 base | qwen3-8b · v1.1-all · 3407 | f16 · ollama · stored · 0 · all | `ollama-greedy` (seed 3407) | 1.2.0 · 1.0.0 | 151 · 0 | scored, check-result OK |
| [`w10-8b-all-q4km`](final/runs/w10-8b-all-q4km.json) [config](../../finetune/configs/w10/runs/w10-8b-all-q4km.json) | C3 treat | qwen3-8b · v1.1-all · 3407 | q4_k_m · ollama · stored · 0 · all | `ollama-greedy` (seed 3407) | 1.2.0 · 1.0.0 | 151 · 0 | scored, check-result OK |
| [`w10-8b-all-q4km-2stage`](final/runs/w10-8b-all-q4km-2stage.json) [config](../../finetune/configs/w10/runs/w10-8b-all-q4km-2stage.json) | C4 base, C5 base | qwen3-8b · v1.1-all · 3407 | q4_k_m · ollama · two-stage · 0 · generation+edit | `ollama-greedy` (seed 3407) | 1.2.0 · 1.0.0 | 129 · 1 | scored, check-result OK |
| [`w10-8b-all-q4km-1stage`](final/runs/w10-8b-all-q4km-1stage.json) [config](../../finetune/configs/w10/runs/w10-8b-all-q4km-1stage.json) | C4 treat | qwen3-8b · v1.1-all · 3407 | q4_k_m · ollama · one-stage · 0 · generation+edit | `ollama-greedy` (seed 3407) | 1.2.0 · 1.0.0 | 129 · 0 | scored, check-result OK |
| [`w10-8b-all-q4km-2stage-r2`](final/runs/w10-8b-all-q4km-2stage-r2.json) [config](../../finetune/configs/w10/runs/w10-8b-all-q4km-2stage-r2.json) | C5 treat | qwen3-8b · v1.1-all · 3407 | q4_k_m · ollama · two-stage · 2 · generation+edit | `ollama-greedy` (seed 3407) | 1.2.0 · 1.0.0 | 129 · 1 | scored, check-result OK |
| [`w10-8b-n500-nf4-s3408`](final/runs/w10-8b-n500-nf4-s3408.json) [config](../../finetune/configs/w10/runs/w10-8b-n500-nf4-s3408.json) | C7 treat | qwen3-8b · v1.1-n500 · 3408 | nf4-lora · hf-worker · stored · 0 · all | `hf-greedy` (greedy, no seed) | 1.2.0 · 1.0.0 | 151 · 0 | scored, check-result OK |
| `w10-8b-n500para-nf4` [config](../../finetune/configs/w10/runs/w10-8b-n500para-nf4.json) | C6 treat | qwen3-8b · v1.1-n500-para · 3407 | nf4-lora · hf-worker · stored · 0 · all | `hf-greedy` (greedy, no seed) | — | — | **blocked: no data** |
<!-- final:end runs -->

## 2. Missing cells

<!-- final:begin missing -->
| Cell | Baseline | Treatment | Every metric | Why |
|---|---|---|---|---|
| C6-augment | `w10-8b-n500-nf4` | `w10-8b-n500para-nf4` | **missing** (no number reported) | `w10-8b-n500para-nf4`: blocked |
<!-- final:end missing -->

- **C6 augment:** blocked. There is no paraphrase training set: the data pipeline's paraphrase step never ran. The
  requirements for that set are frozen in `protocol.json` (`trainSets.v1.1-n500-para.requires`). A data-pipeline
  session has to build it and freeze its train.jsonl hash before the 7.09 GPU h run.
- No number in this report is an estimate standing in for a missing run.

## 3. Results per cell

### C1 size — Qwen3-8B vs Qwen3-4B (both on the 500-record subset)

<!-- final:begin C1-size -->
Baseline [config](../../finetune/configs/w10/runs/w10-8b-n500-nf4.json) · [raw](../runs/w10/w10-8b-n500-nf4/); treatment [config](../../finetune/configs/w10/runs/w10-4b-n500-nf4.json) · [raw](../runs/w10/w10-4b-n500-nf4/); cell in [matrix.json](../../finetune/configs/w10/matrix.json). Varies **baseModel**; n = 151 records.

| Slice · metric | [`w10-8b-n500-nf4`](final/runs/w10-8b-n500-nf4.json) | [`w10-4b-n500-nf4`](final/runs/w10-4b-n500-nf4.json) | Δ | 95 % CI of Δ | Source key |
|---|---:|---:|---:|---:|---|
| task=usecase · useCases | 0.606 | 0.599 | −0.006 | [−0.053, +0.041] | `slices[task=usecase].prf.useCases.f1` |
| task=usecase · actors | 0.872 | 0.847 | −0.024 | [−0.082, +0.027] | `slices[task=usecase].prf.actors.f1` |
| task=usecase · useCaseRelationsTyped | 0.522 | 0.531 | +0.010 | [−0.033, +0.054] | `slices[task=usecase].prf.useCaseRelationsTyped.f1` |
| task=class · classes | 0.752 | 0.774 | +0.022 | [−0.059, +0.102] | `slices[task=class].prf.classes.f1` |
| task=class · attributesTyped | 0.603 | 0.608 | +0.004 | [−0.061, +0.071] | `slices[task=class].prf.attributesTyped.f1` |
| task=class · classRelationsTyped | 0.494 | 0.482 | −0.012 | [−0.092, +0.073] | `slices[task=class].prf.classRelationsTyped.f1` |
| task=edit · changes | 0.950 | 0.895 | −0.055 | [−0.121, −0.005] | `slices[task=edit].prf.changes.f1` |
| task=edit · untouchedKept | 0.996 | 0.990 | −0.006 | [−0.014, +0.001] | `slices[task=edit].untouchedKept` |
| task=repair · changes | 0.709 | 0.648 | −0.061 | [−0.160, +0.033] | `slices[task=repair].prf.changes.f1` |
| overall · jsonStrict | 0.974 | 0.974 | +0.000 | [−0.033, +0.033] | `slices[overall].flags.jsonStrict` |
| overall · forbiddenOutput | 0.000 | 0.000 | +0.000 | [+0.000, +0.000] | `slices[overall].flags.forbiddenOutput` |
| overall · schemaValid | 0.960 | 0.967 | +0.007 | [−0.033, +0.046] | `slices[overall].flags.schemaValid` |
| overall · lintClean | 0.907 | 0.894 | −0.013 | [−0.073, +0.046] | `slices[overall].flags.lintClean` |
| task=usecase · schemaValid | 0.977 | 1.000 | +0.023 | [+0.000, +0.068] | `slices[task=usecase].flags.schemaValid` |
| task=class · schemaValid | 0.909 | 0.909 | +0.000 | [−0.114, +0.114] | `slices[task=class].flags.schemaValid` |
| task=edit · schemaValid | 1.000 | 1.000 | +0.000 | [+0.000, +0.000] | `slices[task=edit].flags.schemaValid` |
| task=usecase · lintClean | 0.886 | 1.000 | +0.114 | [+0.023, +0.205] | `slices[task=usecase].flags.lintClean` |
| task=class · lintClean | 0.841 | 0.750 | −0.091 | [−0.250, +0.068] | `slices[task=class].flags.lintClean` |
| task=edit · lintClean | 0.976 | 0.927 | −0.049 | [−0.122, +0.000] | `slices[task=edit].flags.lintClean` |
| task=usecase\|language=vi · useCases | 0.454 | 0.452 | −0.002 | [−0.104, +0.109] | `slices[task=usecase\|language=vi].prf.useCases.f1` |
| task=usecase\|domain=unseen · useCases | 0.653 | 0.626 | −0.027 | [−0.102, +0.057] | `slices[task=usecase\|domain=unseen].prf.useCases.f1` |
| task=class\|language=vi · classes | 0.761 | 0.792 | +0.030 | [−0.036, +0.132] | `slices[task=class\|language=vi].prf.classes.f1` |
| task=class\|domain=unseen · classes | 0.860 | 0.818 | −0.042 | [−0.172, +0.069] | `slices[task=class\|domain=unseen].prf.classes.f1` |
| resources · tokens in | 367,701 | 367,701 | | | `resources.tokensIn` |
| resources · tokens out | 150,953 | 153,080 | | | `resources.tokensOut` |
| resources · model calls | 151 | 151 | | | `resources.calls` |
| resources · answers cut at 6144 tokens | 4 | 4 | | | `resources.truncated` |
| resources · s/record mean | 102.05 | 103.44 | | | `resources.secondsPerRecord.mean` |
| resources · s/record p50 | 51.70 | 54.16 | | | `resources.secondsPerRecord.p50` |
| resources · s/record p95 | 559.10 | 460.50 | | | `resources.secondsPerRecord.p95` |
| unanswered records | 0 | 0 | | | `missing` |

Post-hoc sensitivity rows (not in the frozen protocol; same arms, fewer records):

| Row | n | [`w10-8b-n500-nf4`](final/runs/w10-8b-n500-nf4.json) | [`w10-4b-n500-nf4`](final/runs/w10-4b-n500-nf4.json) | Δ | 95 % CI of Δ | Excluded test lines |
|---|---:|---:|---:|---:|---:|---|
| edit · changes F1 without line 101 | 40 | 0.957 | 0.898 | −0.059 | [−0.125, −0.009] | 101 |
| class · classes F1 without records cut in either arm | 37 | 0.816 | 0.827 | +0.010 | [−0.034, +0.055] | 24, 36, 38, 42, 44, 48, 56 |
| class · attributesTyped F1 without records cut in either arm | 37 | 0.655 | 0.645 | −0.010 | [−0.049, +0.032] | 24, 36, 38, 42, 44, 48, 56 |
| class · classRelationsTyped F1 without records cut in either arm | 37 | 0.540 | 0.507 | −0.034 | [−0.103, +0.029] | 24, 36, 38, 42, 44, 48, 56 |
<!-- final:end C1-size -->

**Reading.** At 500 training records, the 4B model's generation F1 is level with the 8B model's:
- every use case and class headline CI contains 0;
- both arms cut 4 class answers at 6144 tokens.

The 8B model is ahead on edit changes F1: Δ −0.055, CI [−0.121, −0.005], and the same without line 101. Repair
points the same way, but its CI contains 0 (n = 22).

Lint-clean moves in opposite directions by task: use case +0.114 for 4B (CI excludes 0), class −0.091 (CI contains
0). So it does not favour one size overall.

Against the seed spread (C7 noise-floor table): every use case and class headline F1 difference except actors is
within it, and the edit changes difference (−0.055) is larger than the seed difference (−0.033). The edit gap
therefore survives the frozen C7 rule, by 0.022.

Checkpoint sets: both arms kept the lowest validation loss among steps 31/62/93/124/126. The 4B arm kept **126**,
from an evaluation at the last step that transformers 5.16.1 adds and the protocol text did not foresee (§7). The
rule was the same for both arms.

### C2 data — 500 vs all 1339 training records (equal epochs)

<!-- final:begin C2-data -->
Baseline [config](../../finetune/configs/w10/runs/w10-8b-n500-nf4.json) · [raw](../runs/w10/w10-8b-n500-nf4/); treatment [config](../../finetune/configs/w10/runs/w10-8b-all-nf4.json) · [raw](../runs/w10/w10-8b-all-nf4/); cell in [matrix.json](../../finetune/configs/w10/matrix.json). Varies **trainSet**; n = 151 records.

| Slice · metric | [`w10-8b-n500-nf4`](final/runs/w10-8b-n500-nf4.json) | [`w10-8b-all-nf4`](final/runs/w10-8b-all-nf4.json) | Δ | 95 % CI of Δ | Source key |
|---|---:|---:|---:|---:|---|
| task=usecase · useCases | 0.606 | 0.615 | +0.009 | [−0.026, +0.043] | `slices[task=usecase].prf.useCases.f1` |
| task=usecase · actors | 0.872 | 0.880 | +0.008 | [−0.022, +0.043] | `slices[task=usecase].prf.actors.f1` |
| task=usecase · useCaseRelationsTyped | 0.522 | 0.546 | +0.024 | [−0.011, +0.057] | `slices[task=usecase].prf.useCaseRelationsTyped.f1` |
| task=class · classes | 0.752 | 0.810 | +0.058 | [+0.000, +0.130] | `slices[task=class].prf.classes.f1` |
| task=class · attributesTyped | 0.603 | 0.651 | +0.048 | [+0.004, +0.106] | `slices[task=class].prf.attributesTyped.f1` |
| task=class · classRelationsTyped | 0.494 | 0.608 | +0.114 | [+0.066, +0.167] | `slices[task=class].prf.classRelationsTyped.f1` |
| task=edit · changes | 0.950 | 0.953 | +0.003 | [−0.018, +0.023] | `slices[task=edit].prf.changes.f1` |
| task=edit · untouchedKept | 0.996 | 0.997 | +0.002 | [−0.001, +0.005] | `slices[task=edit].untouchedKept` |
| task=repair · changes | 0.709 | 0.783 | +0.074 | [−0.039, +0.204] | `slices[task=repair].prf.changes.f1` |
| overall · jsonStrict | 0.974 | 0.993 | +0.020 | [−0.007, +0.053] | `slices[overall].flags.jsonStrict` |
| overall · forbiddenOutput | 0.000 | 0.000 | +0.000 | [+0.000, +0.000] | `slices[overall].flags.forbiddenOutput` |
| overall · schemaValid | 0.960 | 0.993 | +0.033 | [+0.000, +0.066] | `slices[overall].flags.schemaValid` |
| overall · lintClean | 0.907 | 0.921 | +0.013 | [−0.040, +0.066] | `slices[overall].flags.lintClean` |
| task=usecase · schemaValid | 0.977 | 1.000 | +0.023 | [+0.000, +0.068] | `slices[task=usecase].flags.schemaValid` |
| task=class · schemaValid | 0.909 | 1.000 | +0.091 | [+0.023, +0.182] | `slices[task=class].flags.schemaValid` |
| task=edit · schemaValid | 1.000 | 0.976 | −0.024 | [−0.073, +0.000] | `slices[task=edit].flags.schemaValid` |
| task=usecase · lintClean | 0.886 | 0.977 | +0.091 | [+0.000, +0.205] | `slices[task=usecase].flags.lintClean` |
| task=class · lintClean | 0.841 | 0.818 | −0.023 | [−0.136, +0.091] | `slices[task=class].flags.lintClean` |
| task=edit · lintClean | 0.976 | 0.927 | −0.049 | [−0.122, +0.000] | `slices[task=edit].flags.lintClean` |
| task=usecase\|language=vi · useCases | 0.454 | 0.434 | −0.020 | [−0.111, +0.055] | `slices[task=usecase\|language=vi].prf.useCases.f1` |
| task=usecase\|domain=unseen · useCases | 0.653 | 0.638 | −0.015 | [−0.087, +0.060] | `slices[task=usecase\|domain=unseen].prf.useCases.f1` |
| task=class\|language=vi · classes | 0.761 | 0.785 | +0.024 | [−0.048, +0.120] | `slices[task=class\|language=vi].prf.classes.f1` |
| task=class\|domain=unseen · classes | 0.860 | 0.855 | −0.005 | [−0.039, +0.041] | `slices[task=class\|domain=unseen].prf.classes.f1` |
| resources · tokens in | 367,701 | 367,701 | | | `resources.tokensIn` |
| resources · tokens out | 150,953 | 135,525 | | | `resources.tokensOut` |
| resources · model calls | 151 | 151 | | | `resources.calls` |
| resources · answers cut at 6144 tokens | 4 | 0 | | | `resources.truncated` |
| resources · s/record mean | 102.05 | 82.63 | | | `resources.secondsPerRecord.mean` |
| resources · s/record p50 | 51.70 | 63.68 | | | `resources.secondsPerRecord.p50` |
| resources · s/record p95 | 559.10 | 193.83 | | | `resources.secondsPerRecord.p95` |
| unanswered records | 0 | 0 | | | `missing` |

Post-hoc sensitivity rows (not in the frozen protocol; same arms, fewer records):

| Row | n | [`w10-8b-n500-nf4`](final/runs/w10-8b-n500-nf4.json) | [`w10-8b-all-nf4`](final/runs/w10-8b-all-nf4.json) | Δ | 95 % CI of Δ | Excluded test lines |
|---|---:|---:|---:|---:|---:|---|
| edit · changes F1 without line 101 | 40 | 0.957 | 0.956 | −0.001 | [−0.021, +0.017] | 101 |
| class · classes F1 without records cut in either arm | 40 | 0.814 | 0.818 | +0.004 | [−0.030, +0.037] | 24, 38, 44, 48 |
| class · attributesTyped F1 without records cut in either arm | 40 | 0.652 | 0.658 | +0.006 | [−0.014, +0.027] | 24, 38, 44, 48 |
| class · classRelationsTyped F1 without records cut in either arm | 40 | 0.538 | 0.629 | +0.091 | [+0.049, +0.134] | 24, 38, 44, 48 |
<!-- final:end C2-data -->

**Reading.** With all 1339 records, class relations-typed F1 is higher by +0.114, CI [+0.066, +0.167]. It stays
higher, +0.091 [+0.049, +0.134], after the post-hoc removal of the 4 class records the n500 model cut at 6144 tokens
(test lines 24, 38, 44, 48). On those 40 records, the classes and attributes-typed differences shrink to
+0.004 / +0.006, and their CIs contain 0. So the class-entity gap on all 44 records comes from those 4 cut answers,
while the relations gap remains.

Use case, edit and repair differences all have CIs containing 0.

Against the seed spread (C7): the relations-typed difference (+0.114) is larger than the seed difference on the same
row (−0.073). On the 40 records without cut answers it is +0.091 against −0.069 (both post-hoc rows). It survives
the frozen C7 rule, but by a modest margin: 1.6 and 1.3 times the seed difference. The class-entity rows without the cut records
(+0.004 / +0.006) are within the seed difference (−0.026 / −0.027).

The design is same-epochs: data size and optimiser steps (126 vs 336) change together. This cell cannot separate the
two. The all-data arm is the reused v1 demo adapter, rescored with the frozen scorer.

### C3 quantisation — F16 vs q4_k_m of the same F16 file (Ollama 0.40.6)

<!-- final:begin C3-quant -->
Baseline [config](../../finetune/configs/w10/runs/w10-8b-all-f16.json) · [raw](../runs/w10/w10-8b-all-f16/); treatment [config](../../finetune/configs/w10/runs/w10-8b-all-q4km.json) · [raw](../runs/w10/w10-8b-all-q4km/); cell in [matrix.json](../../finetune/configs/w10/matrix.json). Varies **weights**; n = 151 records.

| Slice · metric | [`w10-8b-all-f16`](final/runs/w10-8b-all-f16.json) | [`w10-8b-all-q4km`](final/runs/w10-8b-all-q4km.json) | Δ | 95 % CI of Δ | [`w10-8b-all-nf4`](final/runs/w10-8b-all-nf4.json) (reference) | Source key |
|---|---:|---:|---:|---:|---:|---|
| task=usecase · useCases | 0.625 | 0.617 | −0.008 | [−0.035, +0.017] | 0.615 | `slices[task=usecase].prf.useCases.f1` |
| task=usecase · actors | 0.880 | 0.868 | −0.012 | [−0.046, +0.015] | 0.880 | `slices[task=usecase].prf.actors.f1` |
| task=usecase · useCaseRelationsTyped | 0.550 | 0.530 | −0.021 | [−0.043, +0.001] | 0.546 | `slices[task=usecase].prf.useCaseRelationsTyped.f1` |
| task=class · classes | 0.829 | 0.827 | −0.002 | [−0.033, +0.028] | 0.810 | `slices[task=class].prf.classes.f1` |
| task=class · attributesTyped | 0.671 | 0.654 | −0.016 | [−0.050, +0.016] | 0.651 | `slices[task=class].prf.attributesTyped.f1` |
| task=class · classRelationsTyped | 0.601 | 0.578 | −0.022 | [−0.074, +0.029] | 0.608 | `slices[task=class].prf.classRelationsTyped.f1` |
| task=edit · changes | 0.965 | 0.680 | −0.285 | [−0.569, −0.014] | 0.953 | `slices[task=edit].prf.changes.f1` |
| task=edit · untouchedKept | 0.999 | 0.988 | −0.010 | [−0.029, −0.000] | 0.997 | `slices[task=edit].untouchedKept` |
| task=repair · changes | 0.793 | 0.796 | +0.004 | [+0.000, +0.017] | 0.783 | `slices[task=repair].prf.changes.f1` |
| overall · jsonStrict | 1.000 | 0.993 | −0.007 | [−0.020, +0.000] | 0.993 | `slices[overall].flags.jsonStrict` |
| overall · forbiddenOutput | 0.000 | 0.000 | +0.000 | [+0.000, +0.000] | 0.000 | `slices[overall].flags.forbiddenOutput` |
| overall · schemaValid | 0.993 | 0.974 | −0.020 | [−0.053, +0.007] | 0.993 | `slices[overall].flags.schemaValid` |
| overall · lintClean | 0.934 | 0.901 | −0.033 | [−0.073, +0.000] | 0.921 | `slices[overall].flags.lintClean` |
| task=usecase · schemaValid | 1.000 | 0.977 | −0.023 | [−0.068, +0.000] | 1.000 | `slices[task=usecase].flags.schemaValid` |
| task=class · schemaValid | 0.977 | 0.977 | +0.000 | [−0.068, +0.068] | 1.000 | `slices[task=class].flags.schemaValid` |
| task=edit · schemaValid | 1.000 | 0.951 | −0.049 | [−0.122, +0.000] | 0.976 | `slices[task=edit].flags.schemaValid` |
| task=usecase · lintClean | 0.977 | 0.932 | −0.045 | [−0.114, +0.000] | 0.977 | `slices[task=usecase].flags.lintClean` |
| task=class · lintClean | 0.864 | 0.841 | −0.023 | [−0.136, +0.068] | 0.818 | `slices[task=class].flags.lintClean` |
| task=edit · lintClean | 0.927 | 0.878 | −0.049 | [−0.122, +0.000] | 0.927 | `slices[task=edit].flags.lintClean` |
| task=usecase\|language=vi · useCases | 0.460 | 0.436 | −0.024 | [−0.098, +0.046] | 0.434 | `slices[task=usecase\|language=vi].prf.useCases.f1` |
| task=usecase\|domain=unseen · useCases | 0.660 | 0.640 | −0.020 | [−0.049, +0.002] | 0.638 | `slices[task=usecase\|domain=unseen].prf.useCases.f1` |
| task=class\|language=vi · classes | 0.837 | 0.802 | −0.035 | [−0.079, −0.003] | 0.785 | `slices[task=class\|language=vi].prf.classes.f1` |
| task=class\|domain=unseen · classes | 0.900 | 0.890 | −0.011 | [−0.056, +0.037] | 0.855 | `slices[task=class\|domain=unseen].prf.classes.f1` |
| resources · tokens in | 367,701 | 367,701 | | | 367,701 | `resources.tokensIn` |
| resources · tokens out | 137,468 | 144,464 | | | 135,525 | `resources.tokensOut` |
| resources · model calls | 151 | 151 | | | 151 | `resources.calls` |
| resources · answers cut at 6144 tokens | 0 | 1 | | | 0 | `resources.truncated` |
| resources · s/record mean | 55.68 | 38.48 | | | 82.63 | `resources.secondsPerRecord.mean` |
| resources · s/record p50 | 43.14 | 28.48 | | | 63.68 | `resources.secondsPerRecord.p50` |
| resources · s/record p95 | 137.34 | 94.55 | | | 193.83 | `resources.secondsPerRecord.p95` |
| unanswered records | 0 | 0 | | | 0 | `missing` |

Post-hoc sensitivity rows (not in the frozen protocol; same arms, fewer records):

| Row | n | [`w10-8b-all-f16`](final/runs/w10-8b-all-f16.json) | [`w10-8b-all-q4km`](final/runs/w10-8b-all-q4km.json) | Δ | 95 % CI of Δ | Excluded test lines |
|---|---:|---:|---:|---:|---:|---|
| edit · changes F1 without line 101 | 40 | 0.968 | 0.934 | −0.034 | [−0.064, −0.009] | 101 |
<!-- final:end C3-quant -->

**Reading.** Generation: quantising to q4_k_m changes use case and class headline F1 by −0.002 to −0.022, and every
CI contains 0. Lint-clean is −0.033 overall, with a CI touching 0.

Edit changes F1 shows −0.285. That comes from **one record, line 101**, where the q4_k_m answer has 96 spurious
changes. Without it the difference is −0.034, CI [−0.064, −0.009].

The q4_k_m arm is the F16 file **re-quantised** with llama.cpp b11681. The demo file comes from an older conversion
and gives a different hash (§6), so both arms come from one F16 conversion and differ only in quantisation.

Resources:
- the files are 16.39 GB vs 5.03 GB;
- per-record latency is lower for q4_k_m, but the deployments differ: F16 ran one server spread over both T4s,
  q4_k_m one server per T4. Latency rows compare deployments, not only weights.

The nf4 HF-worker score of the same adapter (reference column) is within 0.020 of F16 on every use case and class
headline row.

### C4 stages — two-stage vs one-stage generation (demo q4_k_m)

<!-- final:begin C4-stages -->
Baseline [config](../../finetune/configs/w10/runs/w10-8b-all-q4km-2stage.json) · [raw](../runs/w10/w10-8b-all-q4km-2stage/); treatment [config](../../finetune/configs/w10/runs/w10-8b-all-q4km-1stage.json) · [raw](../runs/w10/w10-8b-all-q4km-1stage/); cell in [matrix.json](../../finetune/configs/w10/matrix.json). Varies **generation**; n = 129 records.

| Slice · metric | [`w10-8b-all-q4km-2stage`](final/runs/w10-8b-all-q4km-2stage.json) | [`w10-8b-all-q4km-1stage`](final/runs/w10-8b-all-q4km-1stage.json) | Δ | 95 % CI of Δ | Source key |
|---|---:|---:|---:|---:|---|
| task=usecase · useCases | 0.607 | 0.607 | +0.000 | [+0.000, +0.000] | `slices[task=usecase].prf.useCases.f1` |
| task=usecase · actors | 0.872 | 0.872 | +0.000 | [+0.000, +0.000] | `slices[task=usecase].prf.actors.f1` |
| task=usecase · useCaseRelationsTyped | 0.521 | 0.519 | −0.002 | [−0.006, +0.000] | `slices[task=usecase].prf.useCaseRelationsTyped.f1` |
| task=class · classes | 0.739 | 0.721 | −0.018 | [−0.074, +0.038] | `slices[task=class].prf.classes.f1` |
| task=class · attributesTyped | 0.598 | 0.577 | −0.021 | [−0.076, +0.032] | `slices[task=class].prf.attributesTyped.f1` |
| task=class · classRelationsTyped | 0.503 | 0.437 | −0.066 | [−0.136, +0.003] | `slices[task=class].prf.classRelationsTyped.f1` |
| task=edit · changes | 0.684 | 0.684 | +0.000 | [+0.000, +0.000] | `slices[task=edit].prf.changes.f1` |
| task=edit · untouchedKept | 0.989 | 0.989 | +0.000 | [+0.000, +0.000] | `slices[task=edit].untouchedKept` |
| overall · jsonStrict | 0.969 | 0.969 | +0.000 | [−0.031, +0.031] | `slices[overall].flags.jsonStrict` |
| overall · forbiddenOutput | 0.000 | 0.000 | +0.000 | [+0.000, +0.000] | `slices[overall].flags.forbiddenOutput` |
| overall · schemaValid | 0.946 | 0.636 | −0.310 | [−0.388, −0.233] | `slices[overall].flags.schemaValid` |
| overall · lintClean | 0.876 | 0.581 | −0.295 | [−0.372, −0.217] | `slices[overall].flags.lintClean` |
| task=usecase · schemaValid | 0.977 | 0.977 | +0.000 | [+0.000, +0.000] | `slices[task=usecase].flags.schemaValid` |
| task=class · schemaValid | 0.909 | 0.000 | −0.909 | [−0.977, −0.818] | `slices[task=class].flags.schemaValid` |
| task=edit · schemaValid | 0.951 | 0.951 | +0.000 | [+0.000, +0.000] | `slices[task=edit].flags.schemaValid` |
| task=usecase · lintClean | 0.886 | 0.886 | +0.000 | [+0.000, +0.000] | `slices[task=usecase].flags.lintClean` |
| task=class · lintClean | 0.864 | 0.000 | −0.864 | [−0.955, −0.750] | `slices[task=class].flags.lintClean` |
| task=edit · lintClean | 0.878 | 0.878 | +0.000 | [+0.000, +0.000] | `slices[task=edit].flags.lintClean` |
| task=usecase\|language=vi · useCases | 0.441 | 0.441 | +0.000 | [+0.000, +0.000] | `slices[task=usecase\|language=vi].prf.useCases.f1` |
| task=usecase\|domain=unseen · useCases | 0.630 | 0.630 | +0.000 | [+0.000, +0.000] | `slices[task=usecase\|domain=unseen].prf.useCases.f1` |
| task=class\|language=vi · classes | 0.715 | 0.685 | −0.030 | [−0.082, +0.029] | `slices[task=class\|language=vi].prf.classes.f1` |
| task=class\|domain=unseen · classes | 0.796 | 0.794 | −0.003 | [−0.066, +0.080] | `slices[task=class\|domain=unseen].prf.classes.f1` |
| resources · tokens in | 303,803 | 282,621 | | | `resources.tokensIn` |
| resources · tokens out | 129,733 | 130,930 | | | `resources.tokensOut` |
| resources · model calls | 128 | 129 | | | `resources.calls` |
| resources · answers cut at 6144 tokens | 2 | 3 | | | `resources.truncated` |
| resources · s/record mean | 36.00 | 45.14 | | | `resources.secondsPerRecord.mean` |
| resources · s/record p50 | 26.41 | 33.67 | | | `resources.secondsPerRecord.p50` |
| resources · s/record p95 | 86.84 | 98.45 | | | `resources.secondsPerRecord.p95` |
| unanswered records | 1 | 0 | | | `missing` |

Post-hoc sensitivity rows (not in the frozen protocol; same arms, fewer records):

| Row | n | [`w10-8b-all-q4km-2stage`](final/runs/w10-8b-all-q4km-2stage.json) | [`w10-8b-all-q4km-1stage`](final/runs/w10-8b-all-q4km-1stage.json) | Δ | 95 % CI of Δ | Excluded test lines |
|---|---:|---:|---:|---:|---:|---|
| edit · changes F1 without line 101 | 40 | 0.942 | 0.942 | +0.000 | [+0.000, +0.000] | 101 |
| class · classes F1 without records cut in either arm | 41 | 0.757 | 0.759 | +0.002 | [−0.038, +0.049] | 12, 44, 48 |
| class · attributesTyped F1 without records cut in either arm | 41 | 0.606 | 0.608 | +0.002 | [−0.035, +0.045] | 12, 44, 48 |
| class · classRelationsTyped F1 without records cut in either arm | 41 | 0.516 | 0.462 | −0.054 | [−0.116, +0.008] | 12, 44, 48 |
<!-- final:end C4-stages -->

**Reading.** Use case and edit prompts are identical in both arms, so those rows agree by design. The one-record
difference in use case relations-typed is the decoding noise of §5.

On class records, one stage leaves entity F1 within CIs that contain 0, and class relations-typed is −0.066
(CI [−0.136, +0.003]). The format result is the main one: class schema-valid falls from 0.909 to 0.000 (all 44
answers invalid), and class lint-clean drops by −0.864, CI [−0.955, −0.750].

[`docs/handoff/W10.3-AI.md`](../../../docs/handoff/W10.3-AI.md) §2.2 lists the failure kinds: 41 answers use the
class name as the class id, and 3 are not one JSON object.

"One stage" here means the class prompt with an empty use case placeholder (`protocol.pipeline.oneStage`). It is not
one call returning both diagrams, a prompt PROMPT_VERSION 1.2.0 does not have and the model was never trained on.

### C5 repair — no repair vs up to 2 repair rounds (two-stage, demo q4_k_m)

<!-- final:begin C5-repair -->
Baseline [config](../../finetune/configs/w10/runs/w10-8b-all-q4km-2stage.json) · [raw](../runs/w10/w10-8b-all-q4km-2stage/); treatment [config](../../finetune/configs/w10/runs/w10-8b-all-q4km-2stage-r2.json) · [raw](../runs/w10/w10-8b-all-q4km-2stage-r2/); cell in [matrix.json](../../finetune/configs/w10/matrix.json). Varies **repairRounds**; n = 129 records.

| Slice · metric | [`w10-8b-all-q4km-2stage`](final/runs/w10-8b-all-q4km-2stage.json) | [`w10-8b-all-q4km-2stage-r2`](final/runs/w10-8b-all-q4km-2stage-r2.json) | Δ | 95 % CI of Δ | Source key |
|---|---:|---:|---:|---:|---|
| task=usecase · useCases | 0.607 | 0.606 | −0.001 | [−0.003, +0.000] | `slices[task=usecase].prf.useCases.f1` |
| task=usecase · actors | 0.872 | 0.872 | +0.000 | [+0.000, +0.000] | `slices[task=usecase].prf.actors.f1` |
| task=usecase · useCaseRelationsTyped | 0.521 | 0.518 | −0.003 | [−0.008, +0.001] | `slices[task=usecase].prf.useCaseRelationsTyped.f1` |
| task=class · classes | 0.739 | 0.724 | −0.015 | [−0.062, +0.011] | `slices[task=class].prf.classes.f1` |
| task=class · attributesTyped | 0.598 | 0.581 | −0.017 | [−0.057, +0.001] | `slices[task=class].prf.attributesTyped.f1` |
| task=class · classRelationsTyped | 0.503 | 0.498 | −0.005 | [−0.018, +0.000] | `slices[task=class].prf.classRelationsTyped.f1` |
| task=edit · changes | 0.684 | 0.921 | +0.238 | [−0.041, +0.526] | `slices[task=edit].prf.changes.f1` |
| task=edit · untouchedKept | 0.989 | 0.998 | +0.010 | [+0.000, +0.029] | `slices[task=edit].untouchedKept` |
| overall · jsonStrict | 0.969 | 0.961 | −0.008 | [−0.023, +0.000] | `slices[overall].flags.jsonStrict` |
| overall · forbiddenOutput | 0.000 | 0.000 | +0.000 | [+0.000, +0.000] | `slices[overall].flags.forbiddenOutput` |
| overall · schemaValid | 0.946 | 0.961 | +0.016 | [−0.016, +0.047] | `slices[overall].flags.schemaValid` |
| overall · lintClean | 0.876 | 0.953 | +0.078 | [+0.031, +0.132] | `slices[overall].flags.lintClean` |
| task=usecase · schemaValid | 0.977 | 0.977 | +0.000 | [+0.000, +0.000] | `slices[task=usecase].flags.schemaValid` |
| task=class · schemaValid | 0.909 | 0.909 | +0.000 | [−0.068, +0.068] | `slices[task=class].flags.schemaValid` |
| task=edit · schemaValid | 0.951 | 1.000 | +0.049 | [+0.000, +0.122] | `slices[task=edit].flags.schemaValid` |
| task=usecase · lintClean | 0.886 | 0.977 | +0.091 | [+0.023, +0.182] | `slices[task=usecase].flags.lintClean` |
| task=class · lintClean | 0.864 | 0.886 | +0.023 | [−0.045, +0.091] | `slices[task=class].flags.lintClean` |
| task=edit · lintClean | 0.878 | 1.000 | +0.122 | [+0.024, +0.220] | `slices[task=edit].flags.lintClean` |
| task=usecase\|language=vi · useCases | 0.441 | 0.441 | +0.000 | [+0.000, +0.000] | `slices[task=usecase\|language=vi].prf.useCases.f1` |
| task=usecase\|domain=unseen · useCases | 0.630 | 0.630 | +0.000 | [+0.000, +0.000] | `slices[task=usecase\|domain=unseen].prf.useCases.f1` |
| task=class\|language=vi · classes | 0.715 | 0.715 | +0.000 | [+0.000, +0.000] | `slices[task=class\|language=vi].prf.classes.f1` |
| task=class\|domain=unseen · classes | 0.796 | 0.755 | −0.041 | [−0.141, +0.000] | `slices[task=class\|domain=unseen].prf.classes.f1` |
| resources · tokens in | 303,803 | 360,568 | | | `resources.tokensIn` |
| resources · tokens out | 129,733 | 151,376 | | | `resources.tokensOut` |
| resources · model calls | 128 | 143 | | | `resources.calls` |
| resources · answers cut at 6144 tokens | 2 | 1 | | | `resources.truncated` |
| resources · s/record mean | 36.00 | 43.14 | | | `resources.secondsPerRecord.mean` |
| resources · s/record p50 | 26.41 | 27.32 | | | `resources.secondsPerRecord.p50` |
| resources · s/record p95 | 86.84 | 91.56 | | | `resources.secondsPerRecord.p95` |
| unanswered records | 1 | 1 | | | `missing` |

Post-hoc sensitivity rows (not in the frozen protocol; same arms, fewer records):

| Row | n | [`w10-8b-all-q4km-2stage`](final/runs/w10-8b-all-q4km-2stage.json) | [`w10-8b-all-q4km-2stage-r2`](final/runs/w10-8b-all-q4km-2stage-r2.json) | Δ | 95 % CI of Δ | Excluded test lines |
|---|---:|---:|---:|---:|---:|---|
| edit · changes F1 without line 101 | 40 | 0.942 | 0.925 | −0.017 | [−0.052, +0.013] | 101 |
| class · classes F1 without records cut in either arm | 43 | 0.753 | 0.738 | −0.015 | [−0.061, +0.011] | 12 |
| class · attributesTyped F1 without records cut in either arm | 43 | 0.609 | 0.592 | −0.018 | [−0.057, +0.001] | 12 |
| class · classRelationsTyped F1 without records cut in either arm | 43 | 0.516 | 0.511 | −0.005 | [−0.017, +0.000] | 12 |

Before vs after repair inside [`w10-8b-all-q4km-2stage-r2`](final/runs/w10-8b-all-q4km-2stage-r2.json) (`beforeRepair` = first answers):

| Slice · metric | before | after | Δ | Source key (before) |
|---|---:|---:|---:|---|
| overall · schemaValid | 0.946 | 0.961 | +0.016 | `beforeRepair[overall].flags.schemaValid` |
| overall · lintClean | 0.868 | 0.953 | +0.085 | `beforeRepair[overall].flags.lintClean` |
| task=usecase · schemaValid | 0.977 | 0.977 | +0.000 | `beforeRepair[task=usecase].flags.schemaValid` |
| task=usecase · lintClean | 0.886 | 0.977 | +0.091 | `beforeRepair[task=usecase].flags.lintClean` |
| task=class · schemaValid | 0.909 | 0.909 | +0.000 | `beforeRepair[task=class].flags.schemaValid` |
| task=class · lintClean | 0.841 | 0.886 | +0.045 | `beforeRepair[task=class].flags.lintClean` |
| task=edit · schemaValid | 0.951 | 1.000 | +0.049 | `beforeRepair[task=edit].flags.schemaValid` |
| task=edit · lintClean | 0.878 | 1.000 | +0.122 | `beforeRepair[task=edit].flags.lintClean` |
<!-- final:end C5-repair -->

**Reading.** Repair raises lint-clean:
- overall: +0.078, CI [+0.031, +0.132];
- use case: +0.091;
- edit: +0.122;
- class: +0.023, with a CI that contains 0.

Content F1 does not rise: every use case and class headline Δ is ≤ 0.

The +0.238 on edit changes F1 again comes from line 101, where the repaired answer drops the 96 spurious changes,
and its CI contains 0. Without line 101 the difference is −0.017 [−0.052, +0.013].

The cost is 15 more model calls, +18.7 % input tokens, +16.7 % output tokens, and a mean of 43.14 instead of 36.00
seconds per record.

Inside the repair run, the first answers equal the no-repair baseline on all 85 use case and edit records (§5). The
before/after table therefore isolates the repair rounds.

### C7 seed — training seed 3407 vs 3408 (8B, 500 records, optional)

<!-- final:begin C7-seed -->
Baseline [config](../../finetune/configs/w10/runs/w10-8b-n500-nf4.json) · [raw](../runs/w10/w10-8b-n500-nf4/); treatment [config](../../finetune/configs/w10/runs/w10-8b-n500-nf4-s3408.json) · [raw](../runs/w10/w10-8b-n500-nf4-s3408/); cell in [matrix.json](../../finetune/configs/w10/matrix.json). Varies **trainSeed**; n = 151 records.

| Slice · metric | [`w10-8b-n500-nf4`](final/runs/w10-8b-n500-nf4.json) | [`w10-8b-n500-nf4-s3408`](final/runs/w10-8b-n500-nf4-s3408.json) | Δ | 95 % CI of Δ | Source key |
|---|---:|---:|---:|---:|---|
| task=usecase · useCases | 0.606 | 0.624 | +0.019 | [−0.007, +0.047] | `slices[task=usecase].prf.useCases.f1` |
| task=usecase · actors | 0.872 | 0.860 | −0.011 | [−0.038, +0.011] | `slices[task=usecase].prf.actors.f1` |
| task=usecase · useCaseRelationsTyped | 0.522 | 0.543 | +0.021 | [−0.005, +0.044] | `slices[task=usecase].prf.useCaseRelationsTyped.f1` |
| task=class · classes | 0.752 | 0.727 | −0.025 | [−0.106, +0.053] | `slices[task=class].prf.classes.f1` |
| task=class · attributesTyped | 0.603 | 0.576 | −0.028 | [−0.099, +0.042] | `slices[task=class].prf.attributesTyped.f1` |
| task=class · classRelationsTyped | 0.494 | 0.421 | −0.073 | [−0.126, −0.015] | `slices[task=class].prf.classRelationsTyped.f1` |
| task=edit · changes | 0.950 | 0.917 | −0.033 | [−0.104, +0.018] | `slices[task=edit].prf.changes.f1` |
| task=edit · untouchedKept | 0.996 | 0.990 | −0.006 | [−0.022, +0.004] | `slices[task=edit].untouchedKept` |
| task=repair · changes | 0.709 | 0.705 | −0.004 | [−0.088, +0.070] | `slices[task=repair].prf.changes.f1` |
| overall · jsonStrict | 0.974 | 0.967 | −0.007 | [−0.040, +0.026] | `slices[overall].flags.jsonStrict` |
| overall · forbiddenOutput | 0.000 | 0.000 | +0.000 | [+0.000, +0.000] | `slices[overall].flags.forbiddenOutput` |
| overall · schemaValid | 0.960 | 0.960 | +0.000 | [−0.040, +0.040] | `slices[overall].flags.schemaValid` |
| overall · lintClean | 0.907 | 0.881 | −0.026 | [−0.079, +0.026] | `slices[overall].flags.lintClean` |
| task=usecase · schemaValid | 0.977 | 1.000 | +0.023 | [+0.000, +0.068] | `slices[task=usecase].flags.schemaValid` |
| task=class · schemaValid | 0.909 | 0.909 | +0.000 | [−0.114, +0.114] | `slices[task=class].flags.schemaValid` |
| task=edit · schemaValid | 1.000 | 0.951 | −0.049 | [−0.122, +0.000] | `slices[task=edit].flags.schemaValid` |
| task=usecase · lintClean | 0.886 | 0.932 | +0.045 | [−0.045, +0.136] | `slices[task=usecase].flags.lintClean` |
| task=class · lintClean | 0.841 | 0.773 | −0.068 | [−0.182, +0.045] | `slices[task=class].flags.lintClean` |
| task=edit · lintClean | 0.976 | 0.902 | −0.073 | [−0.171, +0.024] | `slices[task=edit].flags.lintClean` |
| task=usecase\|language=vi · useCases | 0.454 | 0.503 | +0.049 | [−0.026, +0.130] | `slices[task=usecase\|language=vi].prf.useCases.f1` |
| task=usecase\|domain=unseen · useCases | 0.653 | 0.660 | +0.007 | [−0.039, +0.065] | `slices[task=usecase\|domain=unseen].prf.useCases.f1` |
| task=class\|language=vi · classes | 0.761 | 0.750 | −0.011 | [−0.039, +0.000] | `slices[task=class\|language=vi].prf.classes.f1` |
| task=class\|domain=unseen · classes | 0.860 | 0.770 | −0.090 | [−0.212, −0.006] | `slices[task=class\|domain=unseen].prf.classes.f1` |
| resources · tokens in | 367,701 | 367,701 | | | `resources.tokensIn` |
| resources · tokens out | 150,953 | 153,237 | | | `resources.tokensOut` |
| resources · model calls | 151 | 151 | | | `resources.calls` |
| resources · answers cut at 6144 tokens | 4 | 4 | | | `resources.truncated` |
| resources · s/record mean | 102.05 | 120.93 | | | `resources.secondsPerRecord.mean` |
| resources · s/record p50 | 51.70 | 53.80 | | | `resources.secondsPerRecord.p50` |
| resources · s/record p95 | 559.10 | 591.00 | | | `resources.secondsPerRecord.p95` |
| unanswered records | 0 | 0 | | | `missing` |

Post-hoc sensitivity rows (not in the frozen protocol; same arms, fewer records):

| Row | n | [`w10-8b-n500-nf4`](final/runs/w10-8b-n500-nf4.json) | [`w10-8b-n500-nf4-s3408`](final/runs/w10-8b-n500-nf4-s3408.json) | Δ | 95 % CI of Δ | Excluded test lines |
|---|---:|---:|---:|---:|---:|---|
| edit · changes F1 without line 101 | 40 | 0.957 | 0.924 | −0.033 | [−0.104, +0.019] | 101 |
| class · classes F1 without records cut in either arm | 37 | 0.815 | 0.789 | −0.026 | [−0.057, +0.002] | 14, 24, 38, 42, 44, 48, 58 |
| class · attributesTyped F1 without records cut in either arm | 37 | 0.649 | 0.622 | −0.027 | [−0.061, +0.002] | 14, 24, 38, 42, 44, 48, 58 |
| class · classRelationsTyped F1 without records cut in either arm | 37 | 0.549 | 0.480 | −0.069 | [−0.112, −0.025] | 14, 24, 38, 42, 44, 48, 58 |
<!-- final:end C7-seed -->

**Reading.** Only the training seed changes (LoRA initialisation and data order); data, steps, recipe, decoding and
test set are the same.
- Most rows move by a few points in either direction: use case and use-case relations F1 up (+0.019 / +0.021),
  every class F1 down.
- **Class relations-typed F1 drops by −0.073, CI [−0.126, −0.015]**, and unseen-domain classes by −0.090,
  CI [−0.212, −0.006]. Both CIs exclude 0 although no factor of the matrix changed.
- So a CI that excludes 0 in another cell is not enough on its own to call a training factor's effect real for C1,
  C2 or C6: the CI covers test sampling, not the seed.
- Both arms cut 4 class answers at 6144 tokens. The seed-3408 arm kept checkpoint-126 (validation loss 0.0789), its
  baseline checkpoint-124 (0.0787), by the same rule (§9).

This is one seed pair, so it is a single draw of the seed difference, not its spread. "Within" in the table below
means a difference cannot be told apart from seed noise. "Larger" means only that it passes the frozen rule, not that
it is significant.

**Noise floor for C1 and C2.** The matrix reading of C7 (frozen in `matrix.json`) is: a C1/C2 difference not larger
than the C7 difference on the same row is reported as within training-seed noise. All three cells share the baseline
`w10-8b-n500-nf4`, so the rows line up. Δ columns are treatment − that baseline.

<!-- final:begin seed-floor -->
| Slice · metric | Δ seed (C7) | Δ C1 | C1 vs seed | Δ C2 | C2 vs seed |
|---|---:|---:|---|---:|---|
| task=usecase · useCases | +0.019 | −0.006 | within | +0.009 | within |
| task=usecase · actors | −0.011 | −0.024 | **larger** | +0.008 | within |
| task=usecase · useCaseRelationsTyped | +0.021 | +0.010 | within | +0.024 | **larger** |
| task=class · classes | −0.025 | +0.022 | within | +0.058 | **larger** |
| task=class · attributesTyped | −0.028 | +0.004 | within | +0.048 | **larger** |
| task=class · classRelationsTyped | −0.073 | −0.012 | within | +0.114 | **larger** |
| task=edit · changes | −0.033 | −0.055 | **larger** | +0.003 | within |
| task=edit · untouchedKept | −0.006 | −0.006 | within | +0.002 | within |
| task=repair · changes | −0.004 | −0.061 | **larger** | +0.074 | **larger** |
| overall · jsonStrict | −0.007 | +0.000 | within | +0.020 | **larger** |
| overall · forbiddenOutput | +0.000 | +0.000 | within | +0.000 | within |
| overall · schemaValid | +0.000 | +0.007 | **larger** | +0.033 | **larger** |
| overall · lintClean | −0.026 | −0.013 | within | +0.013 | within |
| task=usecase · schemaValid | +0.023 | +0.023 | within | +0.023 | within |
| task=class · schemaValid | +0.000 | +0.000 | within | +0.091 | **larger** |
| task=edit · schemaValid | −0.049 | +0.000 | within | −0.024 | within |
| task=usecase · lintClean | +0.045 | +0.114 | **larger** | +0.091 | **larger** |
| task=class · lintClean | −0.068 | −0.091 | **larger** | −0.023 | within |
| task=edit · lintClean | −0.073 | −0.049 | within | −0.049 | within |
| task=usecase\|language=vi · useCases | +0.049 | −0.002 | within | −0.020 | within |
| task=usecase\|domain=unseen · useCases | +0.007 | −0.027 | **larger** | −0.015 | **larger** |
| task=class\|language=vi · classes | −0.011 | +0.030 | **larger** | +0.024 | **larger** |
| task=class\|domain=unseen · classes | −0.090 | −0.042 | within | −0.005 | within |
<!-- final:end seed-floor -->

## 4. Edit line 101

The **same edit record (test line 101)** decides edit changes F1 in every q4_k_m run. Each cell above also reports
that metric without it. Claims about edit quality should quote both numbers.

## 5. Repeats and variance

<!-- final:begin determinism -->
| Pair (same prompt) | Weights | Tasks | Identical answers |
|---|---|---|---:|
| [`w10-8b-all-q4km-2stage`](final/runs/w10-8b-all-q4km-2stage.json) vs [`w10-8b-all-q4km-2stage-r2`](final/runs/w10-8b-all-q4km-2stage-r2.json) (first answers) | demo q4_k_m, both | usecase + edit | 85/85 |
| [`w10-8b-all-q4km-2stage`](final/runs/w10-8b-all-q4km-2stage.json) vs [`w10-8b-all-q4km-1stage`](final/runs/w10-8b-all-q4km-1stage.json) | demo q4_k_m, both | usecase + edit | 84/85 |
| [`w10-8b-all-q4km`](final/runs/w10-8b-all-q4km.json) vs [`w10-8b-all-q4km-2stage`](final/runs/w10-8b-all-q4km-2stage.json) | re-quantised vs demo q4_k_m | usecase + edit | 59/85 |
| [`w10-8b-all-f16`](final/runs/w10-8b-all-f16.json) vs [`w10-8b-all-q4km`](final/runs/w10-8b-all-q4km.json) | F16 vs re-quantised q4_k_m | usecase + class + edit + repair | 54/151 |

| HF evaluation session | Environment check (first v1 batch regenerated on both GPUs, byte-identical) | Libraries |
|---|---|---|
| `w10-8b-n500-nf4` | passed | unsloth 2026.10.6, unsloth_zoo 2026.10.6, transformers 5.16.1, torch 2.11.0+cu128 |
| `w10-4b-n500-nf4` | passed | unsloth 2026.10.6, unsloth_zoo 2026.10.6, transformers 5.16.1, torch 2.11.0+cu128 |
| `w10-8b-n500-nf4-s3408` | passed, passed | unsloth 2026.10.6, unsloth_zoo 2026.10.6, transformers 5.16.1, torch 2.11.0+cu128 |
<!-- final:end determinism -->

**Training seed.** C7 is the only seed repeat in the matrix (8B, 500 records, seed 3407 vs 3408). It moves class
relations-typed F1 by −0.073 with a test-sampling CI that excludes 0. The C7 noise-floor table in §3 compares C1 and
C2 with it row by row. C3–C5 are not trained and reuse one adapter, so the seed does not enter their comparisons;
it does limit how far their results carry over to another training run. Where a CI contains 0, or a difference is
within the seed difference, treat it as unresolved, not as "no effect".

**Decoding.**
- Identical prompts sent to the same demo q4_k_m file on Ollama gave identical answers on 85/85 and 84/85 records.
  A one-record difference between Ollama arms is within that noise.
- The re-quantised and demo q4_k_m files agree on only 59/85 records. They are different weights, so C3 q4_k_m
  numbers must not be mixed with C4/C5 numbers.
- Each HF evaluation session first regenerated the first v1 batch on both GPUs, and the outputs were byte-identical
  to the frozen v1 predictions.

**Test sampling.** The bootstrap CIs in §3 cover this source of variance only.

## 6. Dataset, model and prediction hashes

<!-- final:begin hashes -->
| Item | Frozen sha256 | Recomputed here | Source |
|---|---|---|---|
| test.jsonl (151 records, uml-v1.2.0 = uml-v1.1.0) | `25f3aa59a039ead1596850f40668ba65d0722e457deaab16d29ebf649571c9d9` | **equal** | [protocol.json](../../finetune/configs/w10/protocol.json) |
| test rows of records.jsonl (slices) | `37c8d4171531ffdb3274b2b87233ff875179a08545688095e8b340c44cf9701b` | **equal** | [protocol.json](../../finetune/configs/w10/protocol.json) |
| train set v1.1-all train.jsonl (1339 records) | `0555535765e86b3d3604e8a56e4f002b87f2b0fe03f920f01b19c635765bcc55` | **equal** | [protocol.json](../../finetune/configs/w10/protocol.json) |
| train set v1.1-n500 train.jsonl (500 records) | `5053b764e27760e530ca1392ec7696f7dd4c5cea875bff04c38434c8953cd9fe` | not on this machine | [protocol.json](../../finetune/configs/w10/protocol.json) |
| train set v1.1-n500-para train.jsonl (missing records) | — (no data) | not on this machine | [protocol.json](../../finetune/configs/w10/protocol.json) |
| validation.jsonl (checkpoint selection, every training run) | `351b4635285c0f16bdcff519836ba91ad5be1b1e45a0b0980d5fac15b01f0927` | **equal** | [protocol.json](../../finetune/configs/w10/protocol.json) |
| frozen code `eval/uml_eval/release.py` | `9a4275fb12e0f6d05ced1550bdd3b8489c007b3adfca69dbf5d711d2ce97c16e` | **equal** | [protocol.json](../../finetune/configs/w10/protocol.json) |
| frozen code `eval/uml_eval/metrics.py` | `3d66a7e0e9b1cd132718cb7b754cec7f8fb440d5fc6fd7db7bc5bd1575643236` | **equal** | [protocol.json](../../finetune/configs/w10/protocol.json) |
| frozen code `eval/uml_eval/matching.py` | `fc784309828ba19c2da6e5bb4ad2c012f739a76711dfd71146217b4d4464c240` | **equal** | [protocol.json](../../finetune/configs/w10/protocol.json) |
| frozen code `eval/uml_eval/class_view.py` | `8b61329aea17df3543c84bb239cca200cc5dd00422ffaf268a496be5df5fc90d` | **equal** | [protocol.json](../../finetune/configs/w10/protocol.json) |
| frozen code `schema/uml_schema/lint.py` | `caf22818c1748d7a554a383ff8aa94c7fea4b430cf2675390059c1266d67de83` | **equal** | [protocol.json](../../finetune/configs/w10/protocol.json) |
| frozen code `schema/uml_schema/models.py` | `680572b5959f2f272b0ddef547463604850857e81829a46197d778f7b1bd880d` | **equal** | [protocol.json](../../finetune/configs/w10/protocol.json) |
| frozen code `schema/uml_schema/prompts.py` | `7dc77c1bcd9ac6cb2b8406166db46bafe0097c93bfdff5d14d675f25334fe19f` | **equal** | [protocol.json](../../finetune/configs/w10/protocol.json) |
| frozen code `prompts/prompt_spec.json` | `51a09b97c8343444ce1011ddcbfc03024882b23c6abbb7751fea3cab6c60406f` | **equal** | [protocol.json](../../finetune/configs/w10/protocol.json) |
| frozen code `schema/README.md` | `1664b6c13a333a0704e5f8ca5c1fadbbd772b9b10058caa9297a46c96c26dd41` | **equal** | [protocol.json](../../finetune/configs/w10/protocol.json) |

| Model artifact | sha256 / revision | Source |
|---|---|---|
| base model qwen3-8b: `unsloth/Qwen3-8B-unsloth-bnb-4bit` | HF snapshot 62efd7f9d748e394734a7adae2adf96e13a2abc8 | [artifacts.json](../../finetune/runs/w10/w10-8b-n500-nf4/train/artifacts.json) |
| base model qwen3-4b: `unsloth/Qwen3-4B-unsloth-bnb-4bit` | HF snapshot bbe12ebf9362b3bcbf44e826e4c98910f2c02e72 | [artifacts.json](../../finetune/runs/w10/w10-4b-n500-nf4/train/artifacts.json) |
| adapter v1 (`lora-uml-v1.1`, all 1339 records, seed 3407) — anchor, C3, C4, C5 | `40c3f3f24b191cc0e7bd6696236f5ba64ca33395239634c11a93ca52da2fdc13` | [w10-8b-all-nf4.json](../../finetune/configs/w10/runs/w10-8b-all-nf4.json) |
| adapter `w10-8b-n500-nf4` (best checkpoint-124, eval loss 0.0787) | `5c17e5ca0b6a4beaf7994b7bd19040f5262ed0f00374a1b30b37651e01b8f6b0` | [artifacts.json](../../finetune/runs/w10/w10-8b-n500-nf4/train/artifacts.json) |
| adapter `w10-4b-n500-nf4` (best checkpoint-126, eval loss 0.0850) | `7bee0c2ff6f1db0b3907e0f11c604b7f54dc7d1a0c5ad7589ddf36e47ecbec5a` | [artifacts.json](../../finetune/runs/w10/w10-4b-n500-nf4/train/artifacts.json) |
| adapter `w10-8b-n500-nf4-s3408` (best checkpoint-126, eval loss 0.0789) | `6a5be12399cf3641703ada5cb6c9651fa93b2e5620cbec64325e4a3c7577600f` | [artifacts.json](../../finetune/runs/w10/w10-8b-n500-nf4-s3408/train/artifacts.json) |
| GGUF q4_k_m demo `uml-qwen3-8b-v1.1-q4_k_m.gguf` (llama.cpp b11681) — C4, C5 | `2d914a6dd750884c07af85a25bd693c431eefd74c21fd52f30ead3be28a20f2f` | [protocol.json](../../finetune/configs/w10/protocol.json) |
| GGUF F16 `uml-qwen3-8b-v1.1-f16.gguf` (16,388,044,320 B) — C3 baseline | `b9c509e8ddb3d05b3ac77c35728e420cbbedafaca4c9000a0c56861b7ade3745` | [f16_gguf.json](../runs/w10/w10-8b-all-f16/f16_gguf.json) |
| GGUF q4_k_m re-quantised `uml-qwen3-8b-v1.1-q4_k_m-requant.gguf` (5,027,784,224 B, llama.cpp b11681) — C3 treatment | `5a7bad34ede3b8721c2d00b8e461914af80e1628d1dddc46eedac60d16ca078d` | [requant.json](../runs/w10/w10-8b-all-f16/requant.json) |
| weights hashed by the `w10-8b-all-f16` session on Kaggle | `b9c509e8ddb3d05b3ac77c35728e420cbbedafaca4c9000a0c56861b7ade3745` | [session.json](../runs/w10/w10-8b-all-f16/session.json) |
| weights hashed by the `w10-8b-all-q4km` session on Kaggle | `5a7bad34ede3b8721c2d00b8e461914af80e1628d1dddc46eedac60d16ca078d` | [session.json](../runs/w10/w10-8b-all-q4km/session.json) |
| weights hashed by the `w10-8b-all-q4km-2stage` session on Kaggle | `2d914a6dd750884c07af85a25bd693c431eefd74c21fd52f30ead3be28a20f2f` | [session.json](../runs/w10/w10-8b-all-q4km-2stage/session.json) |
| weights hashed by the `w10-8b-all-q4km-1stage` session on Kaggle | `2d914a6dd750884c07af85a25bd693c431eefd74c21fd52f30ead3be28a20f2f` | [session.json](../runs/w10/w10-8b-all-q4km-1stage/session.json) |
| weights hashed by the `w10-8b-all-q4km-2stage-r2` session on Kaggle | `2d914a6dd750884c07af85a25bd693c431eefd74c21fd52f30ead3be28a20f2f` | [session.json](../runs/w10/w10-8b-all-q4km-2stage-r2/session.json) |

| Run | Prediction file | sha256 | Rows |
|---|---|---|---:|
| `w10-8b-n500-nf4` | [preds.jsonl](../runs/w10/w10-8b-n500-nf4/preds.jsonl) | `c37a23cd4c75bb85ba12846397d29bab01f1d161c48d83f6c4b81ea6cdc3ee88` | 151 |
| `w10-4b-n500-nf4` | [preds.jsonl](../runs/w10/w10-4b-n500-nf4/preds.jsonl) | `49e00cba488fd04b67822b3d11c141f76a5966e955d072ada4a243b8623399a7` | 151 |
| `w10-8b-all-nf4` | [preds-ft-v1.jsonl](../runs/v3/preds-ft-v1.jsonl) | `4323a896fc02e187f39f3f8ca63387f89464cd92f30bcc356b173d5032757d97` | 151 |
| `w10-8b-all-f16` | [raw-0.jsonl](../runs/w10/w10-8b-all-f16/raw-0.jsonl) | `f7d25947f383708460a73bfaa7fed437a67fcd52392646c3ae1ee80edeaef8e5` | 303 |
| `w10-8b-all-q4km` | [raw-0.jsonl](../runs/w10/w10-8b-all-q4km/raw-0.jsonl) | `0aa8fc9e6249f88a3bf6109fe4a763ac6558328fb16625d3110a499b74eaf91a` | 153 |
| `w10-8b-all-q4km` | [raw-1.jsonl](../runs/w10/w10-8b-all-q4km/raw-1.jsonl) | `db759fa046e839bd9fe7ad155c8dd9576f4b1d6e18ae82085af248605a138871` | 151 |
| `w10-8b-all-q4km-2stage` | [raw-0.jsonl](../runs/w10/w10-8b-all-q4km-2stage/raw-0.jsonl) | `7b77fe1ef8199715b8abc9c240fb12128c876906782ea9dadf58c20cad5e637c` | 133 |
| `w10-8b-all-q4km-2stage` | [raw-1.jsonl](../runs/w10/w10-8b-all-q4km-2stage/raw-1.jsonl) | `160dbd8416dd5c95723b8d486caceca624e414d3ef86bd52cf1aaafc58d349e4` | 125 |
| `w10-8b-all-q4km-1stage` | [raw-0.jsonl](../runs/w10/w10-8b-all-q4km-1stage/raw-0.jsonl) | `5bc96255730ce3adcd79aca5ada9f8857a74bbfdca955d57542852b9f60bce9c` | 133 |
| `w10-8b-all-q4km-1stage` | [raw-1.jsonl](../runs/w10/w10-8b-all-q4km-1stage/raw-1.jsonl) | `ec7ed615acd1c627c9b2ad67d9b2d78d9cb6895870d0a3edfde00b6e91ef588b` | 127 |
| `w10-8b-all-q4km-2stage-r2` | [raw-0.jsonl](../runs/w10/w10-8b-all-q4km-2stage-r2/raw-0.jsonl) | `5d0308720218ddb352964c2430ea25fa9e7dadebb510e4e6dc20ef7228f2cdb0` | 141 |
| `w10-8b-all-q4km-2stage-r2` | [raw-1.jsonl](../runs/w10/w10-8b-all-q4km-2stage-r2/raw-1.jsonl) | `2463eaf52ac0c5138686ea5d41ca584e2bd5a193d747926cf993fdc10e36ca8e` | 132 |
| `w10-8b-n500-nf4-s3408` | [preds.jsonl](../runs/w10/w10-8b-n500-nf4-s3408/preds.jsonl) | `7bbf8887fe9564151ad7fe31b7bd32f9589721abc57fccbf15ddf1bda95d665e` | 151 |
<!-- final:end hashes -->

**Not recomputed here:**
- The **v1.1-n500 subset** lives outside the repository (Kaggle dataset `uml-v1-1-0-n500`).
  `py -m uml_eval ablation validate` rebuilds it from uml-v1.1.0 and compares its hash.
- **Model weights.** The GGUF and adapter files were not downloaded. Their hashes come from the Kaggle outputs
  (`artifacts.json`, `adapters.json`, `f16_gguf.json`, `requant.json`). Each Ollama session hashed its weights on
  Kaggle and wrote the result to `session.json`, and those match the table above.

**Code bundle.** The Ollama runs used the bundle uploaded as `uml-w10-code`, made by `py -m uml_eval ablation bundle`
on 2026-10-27: 43 files, `BUNDLE.json` sha256 `4b7f3ab6b3b7efe68c3afd5390e6e843d7d75b2c88864b8c4483e83a7c1e9a8f`. It
predates the scorer fix of §7; prediction never calls the scorer.

## 7. GPU time

<!-- final:begin gpu -->
| Run | Stage | Sessions | Planned h | Measured h | Accelerator | Source |
|---|---|---:|---:|---:|---|---|
| `w10-8b-n500-nf4` | train | 2 | 4.61 | 4.11 | GPU T4 ×2 | [sessions.json](../../finetune/runs/w10/w10-8b-n500-nf4/train/sessions.json) |
| `w10-8b-n500-nf4` | predict | 1 | 2.45 | 2.42 | GPU T4 ×2 | [eval_sessions.json](../runs/w10/w10-8b-n500-nf4/eval_sessions.json) |
| `w10-4b-n500-nf4` | train | 1 | 3.13 | 2.50 | GPU T4 ×2 | [sessions.json](../../finetune/runs/w10/w10-4b-n500-nf4/train/sessions.json) |
| `w10-4b-n500-nf4` | predict | 1 | 1.66 | 2.73 | GPU T4 ×2 | [eval_sessions.json](../runs/w10/w10-4b-n500-nf4/eval_sessions.json) |
| `w10-8b-n500-nf4-s3408` | train | 2 | 4.61 | 3.69 | GPU T4 ×2 | [sessions.json](../../finetune/runs/w10/w10-8b-n500-nf4-s3408/train/sessions.json) |
| `w10-8b-n500-nf4-s3408` | predict | 2 | 2.45 | 3.10 | GPU T4 ×2 | [eval_sessions.json](../runs/w10/w10-8b-n500-nf4-s3408/eval_sessions.json) |
| `w10-8b-all-f16` | prepare, attempt 1 (no output: disk full) | 1 | — | 0.41 | GPU T4 ×2 | [f16-attempt1-nospace.log](../runs/w10/w10-8b-all-f16/f16-attempt1-nospace.log) |
| `w10-8b-all-f16` | prepare: F16 export (MODE f16) | 1 | 0.75 | 0.38 | GPU T4 ×2 | [f16_gguf.json](../runs/w10/w10-8b-all-f16/f16_gguf.json) |
| `w10-8b-all-q4km` | prepare: q4_k_m re-quantisation (MODE requant, CPU) | 1 | — | 0.22 | CPU | [requant.json](../runs/w10/w10-8b-all-f16/requant.json) |
| `w10-8b-all-f16` | predict | 1 | 7.70 | 2.48 | GPU T4 ×2 | [session.json](../runs/w10/w10-8b-all-f16/session.json) |
| `w10-8b-all-q4km` | predict | 1 | 1.51 | 0.94 | GPU T4 ×2 | [session.json](../runs/w10/w10-8b-all-q4km/session.json) |
| `w10-8b-all-q4km-2stage` | predict | 1 | 1.34 | 0.75 | GPU T4 ×2 | [session.json](../runs/w10/w10-8b-all-q4km-2stage/session.json) |
| `w10-8b-all-q4km-1stage` | predict | 1 | 1.34 | 0.96 | GPU T4 ×2 | [session.json](../runs/w10/w10-8b-all-q4km-1stage/session.json) |
| `w10-8b-all-q4km-2stage-r2` | predict | 1 | 1.89 | 0.86 | GPU T4 ×2 | [session.json](../runs/w10/w10-8b-all-q4km-2stage-r2/session.json) |
| **total W10** | | | | **25.32 GPU** + 0.22 CPU | | sum of the rows above |
<!-- final:end gpu -->

**Where the hours come from.** Measured hours are the session hours each notebook recorded. Kaggle's wall time for
the two training runs was longer: 2.61 + 1.61 = 4.22 h (8B) and 2.60 h (4B), as reported in
[`ml/finetune/runs/w10/README.md`](../../finetune/runs/w10/README.md). The quota used by W10.2–W10.3 is therefore
about 0.2 h above the total in the table. The C7 rows are notebook session hours only; their Kaggle wall time was not
recorded.

**Reused v1 anchor.** `w10-8b-all-nf4` was produced before W10 and is not in the total: training 31,061 s (8.63 h,
notebook 9.01 h, [`ml/finetune/runs/v1/RUN.md`](../../finetune/runs/v1/RUN.md)), plus 1.84 h as its share of the
2026-10-20 evaluation session.

**Planned vs measured.** Week 1 was planned at 26.38 GPU h.
- The F16 arm needed 1 session instead of 3: it decoded 16.4 tokens/s against an assumed 7
  ([`collected.json`](../runs/w10/w10-8b-all-f16/collected.json), `budget.ollama` in `protocol.json`).
- The 4B evaluation took longer than planned: HF-worker decoding was not faster for 4B.
- C7 (optional, planned 7.06 h, measured 6.78 h): training took 3.69 h in 2 sessions. Its evaluation needed a second
  session: one GPU worker reached the 2.6 h session stop at 69/76 records, and the resumed session answered the last
  7 records in 0.36 h.

## 8. Exact commands

Scoring and checking, as run (in `ml/eval`; `--gpu-hours` is the value each result record stores):

<!-- final:begin commands -->
```
# w10-8b-n500-nf4
#   train (Kaggle gpu-t4x2): ml/finetune/runs/w10/w10-8b-n500-nf4/train.ipynb
#   predict (Kaggle gpu-t4x2): ml/finetune/runs/w10/w10-8b-n500-nf4/eval.ipynb
py -m uml_eval ablation score --run w10-8b-n500-nf4 --pred runs/w10/w10-8b-n500-nf4/preds.jsonl --gpu-hours 2.419 --out runs/w10/w10-8b-n500-nf4/result.json
py -m uml_eval ablation check-result runs/w10/w10-8b-n500-nf4/result.json
# w10-4b-n500-nf4
#   train (Kaggle gpu-t4x2): ml/finetune/runs/w10/w10-4b-n500-nf4/train.ipynb
#   predict (Kaggle gpu-t4x2): ml/finetune/runs/w10/w10-4b-n500-nf4/eval.ipynb
py -m uml_eval ablation score --run w10-4b-n500-nf4 --pred runs/w10/w10-4b-n500-nf4/preds.jsonl --gpu-hours 2.727 --out runs/w10/w10-4b-n500-nf4/result.json
py -m uml_eval ablation check-result runs/w10/w10-4b-n500-nf4/result.json
# w10-8b-all-nf4
py -m uml_eval ablation score --run w10-8b-all-nf4 --pred runs/v3/preds-ft-v1.jsonl --gpu-hours 1.84 --out runs/w10/w10-8b-all-nf4/result.json
py -m uml_eval ablation check-result runs/w10/w10-8b-all-nf4/result.json
# w10-8b-all-f16
#   prepare (Kaggle gpu-t4x2): ml/eval/kaggle_w10_f16_gguf.ipynb
#   predict (Kaggle gpu-t4x2): ml/eval/kaggle_w10_ollama.ipynb
py -m uml_eval ablation score --run w10-8b-all-f16 --pred runs/w10/w10-8b-all-f16/raw-0.jsonl --gpu-hours 2.48 --out runs/w10/w10-8b-all-f16/result.json
py -m uml_eval ablation check-result runs/w10/w10-8b-all-f16/result.json
# w10-8b-all-q4km
#   predict (Kaggle gpu-t4x2): ml/eval/kaggle_w10_ollama.ipynb
py -m uml_eval ablation score --run w10-8b-all-q4km --pred runs/w10/w10-8b-all-q4km/raw-0.jsonl --pred runs/w10/w10-8b-all-q4km/raw-1.jsonl --gpu-hours 0.94 --out runs/w10/w10-8b-all-q4km/result.json
py -m uml_eval ablation check-result runs/w10/w10-8b-all-q4km/result.json
# w10-8b-all-q4km-2stage
#   predict (Kaggle gpu-t4x2): ml/eval/kaggle_w10_ollama.ipynb
py -m uml_eval ablation score --run w10-8b-all-q4km-2stage --pred runs/w10/w10-8b-all-q4km-2stage/raw-0.jsonl --pred runs/w10/w10-8b-all-q4km-2stage/raw-1.jsonl --gpu-hours 0.75 --out runs/w10/w10-8b-all-q4km-2stage/result.json
py -m uml_eval ablation check-result runs/w10/w10-8b-all-q4km-2stage/result.json
# w10-8b-all-q4km-1stage
#   predict (Kaggle gpu-t4x2): ml/eval/kaggle_w10_ollama.ipynb
py -m uml_eval ablation score --run w10-8b-all-q4km-1stage --pred runs/w10/w10-8b-all-q4km-1stage/raw-0.jsonl --pred runs/w10/w10-8b-all-q4km-1stage/raw-1.jsonl --gpu-hours 0.96 --out runs/w10/w10-8b-all-q4km-1stage/result.json
py -m uml_eval ablation check-result runs/w10/w10-8b-all-q4km-1stage/result.json
# w10-8b-all-q4km-2stage-r2
#   predict (Kaggle gpu-t4x2): ml/eval/kaggle_w10_ollama.ipynb
py -m uml_eval ablation score --run w10-8b-all-q4km-2stage-r2 --pred runs/w10/w10-8b-all-q4km-2stage-r2/raw-0.jsonl --pred runs/w10/w10-8b-all-q4km-2stage-r2/raw-1.jsonl --gpu-hours 0.86 --out runs/w10/w10-8b-all-q4km-2stage-r2/result.json
py -m uml_eval ablation check-result runs/w10/w10-8b-all-q4km-2stage-r2/result.json
# w10-8b-n500-nf4-s3408
#   train (Kaggle gpu-t4x2): ml/finetune/runs/w10/w10-8b-n500-nf4-s3408/train.ipynb
#   predict (Kaggle gpu-t4x2): ml/finetune/runs/w10/w10-8b-n500-nf4-s3408/eval.ipynb
py -m uml_eval ablation score --run w10-8b-n500-nf4-s3408 --pred runs/w10/w10-8b-n500-nf4-s3408/preds.jsonl --gpu-hours 3.095 --out runs/w10/w10-8b-n500-nf4-s3408/result.json
py -m uml_eval ablation check-result runs/w10/w10-8b-n500-nf4-s3408/result.json
```
<!-- final:end commands -->

Kaggle steps and inputs. Notebooks are in the repository; every session runs on GPU T4 ×2.

| Run | Notebook (setting) | Kaggle inputs actually used |
|---|---|---|
| `w10-8b-n500-nf4`, `w10-4b-n500-nf4`, `w10-8b-n500-nf4-s3408` | `ml/finetune/runs/w10/<run>/train.ipynb`, then `eval.ipynb` | train: `uml-v1-1-0-n500` (from `py -m uml_eval ablation subset --train-set v1.1-n500 --out %TEMP%\w10\uml-v1-1-0-n500`); eval: `uml-v1-2-0`, v1 training output version 4, the run's final training output |
| `w10-8b-all-f16` (prepare) | `ml/eval/kaggle_w10_f16_gguf.ipynb`, `MODE = "f16"` (GPU), then `MODE = "requant"` (CPU) | v1 training output version 4; the requant step takes the f16 output |
| `w10-8b-all-q4km` | `ml/eval/kaggle_w10_ollama.ipynb`, `RUN = "w10-8b-all-q4km"` | `uml-v1-2-0`, `uml-w10-code`, output of the requant step (re-quantised file) |
| `w10-8b-all-f16` | same, `RUN = "w10-8b-all-f16"` | `uml-v1-2-0`, `uml-w10-code`, output of the f16 step |
| `w10-8b-all-q4km-2stage`, `-1stage`, `-2stage-r2` | same, `RUN = "<run>"` | `uml-v1-2-0`, `uml-w10-code`, v1 training output version 4 (demo GGUF) |

The run configs of the two C3 runs still list the inputs planned at freeze time. The table above describes what ran,
as recorded in [`docs/handoff/W10.3-AI.md`](../../../docs/handoff/W10.3-AI.md) §7.

How the downloads were collected:
- HF runs: `py finetune/runs/w10/collect.py <run>` (in `ml/`, tracked).
- Ollama runs: a collect script in the git-ignored run folder.

Both end in the scoring commands above, and `final_tables.py` rescoring does not depend on either.

## 9. Deviations and caveats

- **Checkpoint candidates:** the 500-record runs were evaluated 5 times (steps 31/62/93/124/126), not 4 as the
  protocol text says. transformers 5.16.1 also evaluates at the last step. Every arm followed the same rule. The
  4B arm and the seed-3408 arm kept step 126; for seed 3408 steps 124 and 126 differ by 0.000002 in validation loss.
- **Resumed sessions:** each 8B n500 training run was resumed once, after the 2.6 h session stop (seed 3407 at step
  86, seed 3408 at step 94: the train `sessions.json` of each), and the C7 evaluation once from its partial predictions (`eval_sessions.json`). Resuming skips the records already
  answered; both C7 evaluation sessions passed the environment check (§5).
- **Scorer fix after freeze:** on 2026-10-27, with the owner's approval, `metrics.py` stopped crashing on a relation
  entry without `from`/`to` (one one-stage answer). Such an entry now counts as a wrong prediction. The protocol
  hash was updated (§6, `metrics.py`). Every result scored before the fix was rescored and is identical, and
  `--check` rescores all of them with the current scorer.
- **C3 weights differ from the demo file** (hash §6, agreement 59/85 in §5). C3 is about quantisation of one F16
  conversion, not about the shipped demo GGUF.
- **One-stage definition** (C4) and **repair without the service's deterministic auto-fixes** (C5) follow the frozen
  protocol (`pipeline`). They measure the model's behaviour, not the full product service.
- **Latency and GPU hours are Kaggle Tesla T4 numbers.** The demo machine (RTX 3060 6 GB) was not measured here.
- **Unanswered and cut records:**
  - use case line 73 hits the 6144-token limit in all three C4/C5 runs, so its class step (line 74) is unanswered
    in both two-stage arms, as the product would behave;
  - per-run counts are in the `unanswered records` and `answers cut` rows.

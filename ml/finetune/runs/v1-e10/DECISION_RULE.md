# Decision rule v1-e10 — up to 10 epochs with early stopping vs 2 epochs (fixed 2026-11-19, before any output of v1-e10 exists)

## Question

The v1 run kept its last checkpoint because its validation loss was still falling at the last evaluation:

| Step | 84 | 168 (end of epoch 1) | 252 | 336 (end of epoch 2) |
|---|---|---|---|---|
| v1 eval loss | 0.0789 | 0.0710 | 0.0696 | 0.0684 |

Its cosine learning rate had fallen to about 3e-6 by step 310. The mean training loss over the last 42 steps was about
0.048, against an eval loss of 0.0684. Two questions:
1. After how many epochs does the validation loss stop improving (the start of overfitting)?
2. Is the model kept at that point better than v1 on the test split, or only lower in loss?

## Design

| Arm | Adapter | Steps | Notebook |
|---|---|---|---|
| v1 (incumbent, demo model) | `lora-uml-v1.1` (sha256 `40c3f3f2…`) | 336 (2 epochs) | `kaggle_train_uml_v1_1.ipynb` (version 4) |
| v1-e10 (candidate) | `lora-uml-v1.1-e10` | at most 1680 (10 epochs) | `kaggle_train_uml_v1_1_e10.ipynb` |

Everything else is the v1 recipe (`runs/v1/RUN.md`) on the same dataset `uml-v1.1.0` (train 1339, validation 149,
test 151): model, LoRA, optimiser, learning rate 2e-4, cosine schedule, warmup 3 % of all steps, evaluation every
84 steps (half an epoch), seed 3407, loss masking, chat template.

**Early stopping.** After every evaluation: if the last 2 evaluations (one epoch) brought no eval loss strictly lower
than the lowest so far, training stops. The adapter kept is the checkpoint with the lowest eval loss. Without a stop,
training ends after 10 epochs.

Known consequences of the design, stated before the run:
- The cosine schedule is stretched over 1680 steps, so at any shared step v1-e10 has a higher learning rate than v1
  (about 1.85e-4 at step 336 against about 0 for v1). If early stopping fires at epoch k, the kept checkpoint was
  trained with a learning rate that had not decayed. A loss on the test split can therefore come from the schedule,
  not from the number of epochs. If that happens, the follow-up is a run with `EPOCHS = k` (full cosine decay), which
  this rule does not cover.
- Warmup is 3 % of all steps: 50 steps instead of v1's 10.
- The training seed is the same (3407). Seed variance is not measured here; the C7 cell is the reference for it.

## What is recorded

1. **Validation loss** at every evaluation, the epoch where early stopping fired (or "no stop"), and the checkpoint
   kept. The validation split is the one of v1, so the curves are directly comparable. Answer to question 1.
2. **Epoch snapshots** of the adapter at the end of every epoch (`epochs/epoch-N/` in the training output). They are
   kept so that other epochs can be scored later; scoring them is not part of this rule.
3. **Test split**: the kept adapter answers all 151 records (`kaggle_eval_uml_v1_1_e10.ipynb`: the worker of the v1/v3
   evaluations, stored prompt, thinking off, greedy, one attempt; the same batches, split over two GPUs). v1 is not
   rerun: its predictions are `ml/eval/runs/v3/preds-ft-v1.jsonl` (sha256 `4323a896…`), whose `output` field equals
   `ml/eval/runs/v1/preds-finetuned.jsonl` on 151/151 records, i.e. two separate sessions gave the same v1 answers.
   If the `torch` version of the v1-e10 session differs from the v1 sessions, it is reported next to the result.
   Both prediction files are scored offline with `py -m uml_eval score-release`. Answer to question 2.
4. Training hours per session and in total, and seconds per test record.

## Decision rule

### Stage A — test split (decides whether stage B is worth running)

The checks of the v3 rule (`ml/eval/uml_eval/model_decision.py`, test side), with the same thresholds:

| Check | Pass when |
|---|---|
| A1 | records with extra text or no JSON object: v1-e10 ≤ v1 |
| A2 | schema-valid records: v1-e10 ≥ v1 |
| A3 | lint-clean records (no repair): v1-e10 ≥ v1 |
| A4 | no headline micro-F1 (`HEADLINE` of `model_decision.py`) drops by more than 2 points |
| A5 | at least one headline micro-F1 **with a C7 row** (table below) improves with a paired bootstrap 95 % CI that excludes 0, **and** the improvement is larger than the absolute C7 seed difference on that row (`ml/eval/reports/final.md`, seed-floor table). `class · enums` and `class · methods` have no C7 row: A4 gates them, A5 does not count them |

Paired bootstrap: the one of `ml/eval/reports/final_tables.py` (`paired_bootstrap`, 10 000 resamples, seed 3407,
percentiles 2.5/97.5, records paired by test line).

C7 seed differences for the headline rows (Δ of seed 3408 − seed 3407, 8B, 500 records):

| Row | Δ seed |
|---|---:|
| usecase · useCases | +0.019 |
| usecase · actors | −0.011 |
| usecase · useCaseRelationsTyped | +0.021 |
| class · classes | −0.025 |
| class · attributesTyped | −0.028 |
| class · classRelationsTyped | −0.073 |
| edit · changes | −0.033 |
| repair · changes | −0.004 |

Readings:
- **A1–A5 all pass**: v1-e10 is better on the test split. Go to stage B.
- **A1–A4 pass, A5 fails**: no difference that can be told apart from test sampling or seed noise. v1 stays the demo
  model. Reported as "the longer run did not give a measurable gain", not as "no effect".
- **Any of A1–A4 fails**: v1-e10 is worse on that check. v1 stays the demo model.

Rows that are not headline metrics (language and domain slices, lint by task) are reported side by side and are not
gated.

### Stage B — product (only after stage A passes)

1. GGUF q4_k_m of v1-e10 built with **llama.cpp b11681**, the build of the v1 demo file. Not the export of the Unsloth
   path, which builds the newest llama.cpp (the v3 GGUF, b11734, is the suspected cause of v3's field-name errors).
2. The product replay and the product checks of `model_decision.py`, unchanged (`product.*` in `CHECKS`, same
   thresholds). v1-e10 replaces v1 as the demo model only if every check of stage A and stage B passes.

## Changes to this plan

- 2026-11-19, before any run: the first version of this plan fixed 3 epochs without early stopping (v1-e3). It was
  replaced by this design (at most 10 epochs, early stopping) at the supervisor's request. No v1-e3 run was started.

A threshold or check changed after any v1-e10 output exists must be written below with the date and the reason, and
the result must be reported under both the original and the changed rule.

- 2026-11-20, **after** seeing the first run's output: early stopping with `PATIENCE` = 2 fired at step 504 (end of
  epoch 3). Eval loss was lowest at step 336 (0.0675, end of epoch 2), above it at steps 420 and 504 (0.0728 at 504).
  The training loss of steps 431–504 was about 0.04 (the `training_loss` of 0.0058 printed by that resumed session
  sums only its own 74 steps but divides by all 504: 0.0058 × 504 / 74 ≈ 0.040). That run's adapter (`lora-uml-v1.1-e10`, sha256 `34c810fb…`,
  equal to `epochs/epoch-2`) is **the result under the original rule**. At the supervisor's and the project owner's
  request ("a small rise is not yet overfitting"), training continues from the step-430 checkpoint of the first
  session with `PATIENCE` = 4 (two epochs), same everything else. The adapter kept by the continued run is the result
  under the changed rule. If it is still the step-336 checkpoint, the two results are the same adapter. Both are
  reported, with the full eval-loss curve.
- 2026-11-22: the continuation did not resume. Kaggle mounted the newest output (no `ckpt/`), and the notebook then
  started at step 0 instead of stopping (fixed: it now refuses to start when an earlier output without a checkpoint is
  attached). That session became a **second run from step 0** with the same seed, environment and `PATIENCE` = 4; it
  stopped at the 10 h limit at step 354. Eval loss 0.0814 / 0.0722 / 0.0722 / 0.0683 at steps 84 / 168 / 252 / 336,
  against 0.0675 at step 336 in the first run: same seed, different session, a difference of 0.0008. The changed-rule
  result now comes from **this second run**, continued from its own step-354 checkpoint. The first run's step-336
  adapter stays the original-rule result. Run-to-run differences of eval loss below about 0.001 are read as noise.
- 2026-11-22: the second run, continued from its step-354 checkpoint, stopped with `PATIENCE` = 4 at step 672 (end of
  epoch 4). Eval loss 0.0726 / 0.0729 / 0.0837 / 0.0863 at steps 420 / 504 / 588 / 672; lowest still 0.0683 at step
  336. Logged training loss over the same windows: 0.0418 / 0.0413 / 0.0275 / 0.0248, falling while the eval loss
  rises (eval / train ratio 1.7 → 3.5). Its adapter (`lora-uml-v1.1-e10` of that output, sha256 `807dba8a…`, equal to its `epochs/epoch-2`) is the
  changed-rule result. Both rules keep the end of epoch 2, but from two runs, so the adapters differ (`34c810fb…` vs
  `807dba8a…`). **Both are scored** on the test split (`EXPECT_SHA256` in the eval notebook guards the input
  version). Their difference is reported as the run-to-run spread of one recipe (same seed, different sessions).
- 2026-11-24, at the supervisor's request ("about ten epochs are needed to confirm the turning point"): the second run
  continues from its step-672 checkpoint with `PATIENCE` = 99 (no early stop) to the end of epoch 10 (step 1680),
  so the whole validation curve is measured. The changed-rule result becomes the lowest-eval-loss checkpoint of the
  whole 10-epoch run; if that is still step 336, it is the same adapter (`807dba8a…`). The curve itself is the answer
  to question 1.
- 2026-11-25: the first continuation session ran a Kaggle copy of the notebook that still had `PATIENCE` = 4 (the log
  prints `patience 4`), so it resumed correctly from step 672 and stopped again at the next evaluation, step 756 (epoch
  4.5): eval loss 0.0970, lowest still 0.0683 at step 336; training loss over steps 673–756 about 0.013 (the printed
  0.00149 × 756 / 84). Session time 6969 s for 84 steps (about 83 s per step). No rule change: the run continues from
  its step-756 checkpoint with `PATIENCE` = 99 to step 1680.
- 2026-11-26: the session with `PATIENCE` = 99 resumed from step 756 and stopped at the 10 h limit at step 1137
  (epoch 6.77); epoch snapshots 5 and 6 saved. Eval loss 0.1023 / 0.1154 / 0.1237 / 0.1430 at steps 840 / 924 / 1008
  / 1092; lowest still 0.0683 at step 336. Training loss over steps 757–1137 about 0.0076 (the printed 0.00255 ×
  1137 / 381). About 94 s per step including evaluations. 543 steps remain (about 14 h, two sessions).
- 2026-11-27, outcome: shown the curve (lowest eval loss at epoch 2, rising at all 9 later evaluations), the supervisor
  decided to keep v1. The run stops at step 1137 (epoch 6.77); the remaining sessions and the test-split scoring of
  stage A are not run. v1 stays the demo model. Answer to question 1: validation loss stops improving after epoch 2.
  Question 2 is left unanswered by decision, not by result.

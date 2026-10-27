# W10 training runs (C1 size, C2 data; C7 seed, optional)

Kaggle notebooks for the training runs of the frozen ablation matrix (`ml/finetune/configs/w10/`, protocol 1.0.0) and
the scripts that build and collect them. The protocol, the runs and their estimates are frozen there; nothing here
changes them.

| Run | Cell | Notebooks | Estimate | Status |
|---|---|---|---|---|
| `w10-8b-n500-nf4` | C1 baseline, C2 baseline (also C6, C7) | `w10-8b-n500-nf4/{train,eval}.ipynb` | train 2 sessions 4.61 h, eval 1 session 2.45 h | scored (train 4.22 h, eval 2.42 h) |
| `w10-4b-n500-nf4` | C1 treatment | `w10-4b-n500-nf4/{train,eval}.ipynb` | train 2 sessions 3.13 h, eval 1 session 1.66 h | scored (train 2.60 h in 1 session, eval 2.73 h) |
| `w10-8b-all-nf4` | C2 treatment | none (the v1 demo model, reused) | – | scored (`ml/eval/runs/w10/w10-8b-all-nf4/result.json`) |
| `w10-8b-n500-nf4-s3408` | C7 treatment (optional, week 2) | `w10-8b-n500-nf4-s3408/{train,eval}.ipynb` | train 4.61 h, eval 2.45 h | not run |
| `w10-8b-n500para-nf4` | C6 treatment | none | – | blocked: no paraphrase training set (see the run config) |

`py finetune/runs/w10/collect.py` (in `ml/`) prints the current status of every run from the files present.

## Owner steps (Kaggle)

1. **Dataset, once:** in `ml/eval/`, `py -m uml_eval ablation subset --train-set v1.1-n500 --out %TEMP%\w10\uml-v1-1-0-n500`
   (prints `matches the protocol`), then upload its 5 files as the private Kaggle dataset **`uml-v1-1-0-n500`**.
2. **Train** (per run): new Kaggle notebook from `<run>/train.ipynb`; GPU T4 x2, Internet on, input `uml-v1-1-0-n500`;
   **Save Version → Save & Run All**. Each session stops at 2.6 h and ends with one of:
   - `PARTIAL RUN`: Add Input → this notebook's output (**that version only**), Save & Run All again;
   - `TRAINING COMPLETE`: done (126 steps, eval at 31/62/93/124 and at the last step 126, best eval loss kept);
   - `RATE STOP`: the first 10 % of the session was more than 25 % slower than the frozen rate. Do not resume; the run
     has to be re-estimated first (the frozen 4B rate is an assumption, so this is most likely on `w10-4b-n500-nf4`).
3. **Evaluate** (per run): new notebook from `<run>/eval.ipynb`; inputs `uml-v1-2-0`, the v1 training output
   (version 4, `lora-uml-v1.1/`) and the final training output of the run; Save & Run All. It ends with
   `EVAL COMPLETE`, `PARTIAL RUN` (add that version's output as a fourth input and run again) or `ENV CHECK FAILED`
   (the session did not reproduce the frozen v1 outputs: stop and report, nothing from it is scored).
4. **Download** the small files of the *final* versions:
   - training: `train_log.json`, `sessions.json`, `versions.json`, `length_stats.json`, `sanity.json`,
     `artifacts.json` → `ml/finetune/runs/w10/<run>/train/` (tracked);
   - eval: `preds.jsonl`, `eval_sessions.json`, `eval_summary.json`, `envcheck-gpu0.json`, `envcheck-gpu1.json`,
     `eval-gpu0.log`, `eval-gpu1.log`, `versions.json`, `adapters.json` → `ml/eval/runs/w10/<run>/` (git-ignored).
   The adapters stay on Kaggle (the eval notebook reads them as inputs; `artifacts.json` and `adapters.json` hold their
   sha256).
5. **Collect and score** (in `ml/`): `py finetune/runs/w10/collect.py <run>` (or with `--train <download dir>` and
   `--eval <download dir>` to copy the files in). It refuses a run whose training is partial, whose eval missed a
   record or failed an environment check, or whose evaluated adapter is not the trained one; otherwise it runs
   `py -m uml_eval ablation score` + `check-result` and writes `ml/eval/runs/w10/<run>/{collected,result}.json`.

Order: `w10-8b-n500-nf4` first (its run is shared by four cells). After its first session, check the Kaggle quota
page: the budget assumes a T4 x2 session counts its wall time once (KI-075). Then `w10-4b-n500-nf4`, whose first
session measures the assumed 4B rate.

## What the notebooks change against v1_2

Written by `make_notebooks.py` from `ml/finetune/kaggle_train_uml_v1_2.ipynb` and `kaggle_eval_uml_v1_2.ipynb`; every
edit is an exact replacement that must match once, and `py finetune/runs/w10/make_notebooks.py --check` fails when a
notebook differs from what the configs and templates give.

- **train.ipynb:** model, tokenisation, loss masking and `TrainingArguments` cells are byte-identical to v1_2 (seed
  3407 is v1's; the C7 notebook has 3408 in `random_state` and `seed`). Changed: the base model, the dataset (found by
  its frozen train.jsonl sha256, validation checked too), the adapter name, the session stop (2.6 h instead of 10 h)
  and no GGUF export. Added one cell that asserts the schedule (500 records, 63 steps per epoch, 126 steps, eval every
  31, warmup 3) and applies `budget.stopRule` from a measured token rate (a counting wrapper around the collator; the
  window restarts after each evaluation). `sessions.json` records each session's rate.
- **eval.ipynb:** the generation code of the v1_2 worker is unchanged. Batches come from `hf_batches` over all 151
  records and batch k runs on GPU k mod 2 (`assign_batches`; both copied verbatim from `uml_eval.ablation`), so the two
  GPUs and any resume leave every batch as in a one-GPU run. Each session first regenerates the first v1 batch (lines
  81, 17, 19, 7) on both GPUs and stops unless all four outputs equal the frozen `preds-ft-v1.jsonl` by sha256 and
  token count. On resume a finished batch is skipped and an unfinished one is generated whole.

Local checks (2026-10-25, before any Kaggle session): `hf_batches` over the prompt lengths of `preds-ft-v1.jsonl`
gives that file's 41 batches in its order and sizes; both notebooks were run end to end on CPU with a stub model
(see the handoff `docs/handoff/W10.2-AI.md`).

**Five evaluations, not four.** transformers 5.16.1 also evaluates (and saves) at the last step when it is not a
multiple of `eval_steps`, so the 500-record runs evaluate at 31/62/93/124/126 and may keep checkpoint 126. The
protocol text says steps 125–126 are not evaluated and the estimate counts 4 passes; the extra pass costs about
0.17 h (8B) / 0.10 h (4B), inside the session-2 slack. Both C1 arms share it; for C2 it only adds a candidate two steps
after 124. v1 (336 = 4 × 84) had no extra pass.

## GPU hours in the result

`collect.py` passes the summed **eval** session hours to `--gpu-hours`, like the anchor (`w10-8b-all-nf4`: 1.84 h,
its share of the eval session). Training hours are recorded next to it in `collected.json` (`trainHours`, from
`sessions.json`).

## Results

### `w10-8b-n500-nf4` (2026-10-26): complete, scored

Training: 2 sessions (step 86 at the 2.6 h stop, then resumed from checkpoint-86), 4.11 h in `sessions.json`
(2.61 + 1.61 h of notebook wall time; estimate 4.61 h); measured rate 280.7 and 291.6 tokens/s (frozen 303.6, no rate
stop); 1,638,616 tokens per epoch, as frozen; best eval loss 0.0787 at checkpoint 124 (the extra pass at 126 did not
win); sanity 4/4 valid JSON; adapter sha256 `5c17e5ca…`. Evaluation: one session, 2.42 h, environment check identical
on both GPUs, 151/151 answered. `ml/eval/runs/w10/w10-8b-n500-nf4/result.json`, `check-result` OK.

### `w10-4b-n500-nf4` (2026-10-27): complete, scored

Training: one session, 2.60 h of notebook wall time (estimate 3.13 h in 2 sessions); measured 466.3 tokens/s (assumed
485.8, no rate stop); best eval loss 0.0850 at **checkpoint 126**, the extra final-step evaluation (KI-076); sanity 4/4
valid JSON; adapter sha256 `7bee0c2f…`. Evaluation: one session, **2.73 h** (estimate 1.66 h), environment check
identical on both GPUs, 151/151 answered. `ml/eval/runs/w10/w10-4b-n500-nf4/result.json`, `check-result` OK.

The 4B evaluation estimate was wrong: it assumed the HF worker decodes 1.6× faster for 4B, but seconds per record were
the same as 8B (103.4 vs 102.1 mean). On a T4 with nf4 weights and these batch sizes, decoding is not bound by model
size. Week-1 total for C1 + C2 so far: 4.22 + 2.42 + 2.60 + 2.73 = 11.97 h against 11.85 h planned.

### C1 size: Qwen3-8B vs Qwen3-4B (both on the 500-record subset, same recipe)

| Slice | Metric | 8B | 4B | Δ (4B − 8B) |
|---|---|---|---|---|
| use case | useCases / actors / relations-typed F1 | 0.606 / 0.872 / 0.522 | 0.599 / 0.847 / 0.531 | −0.006 / −0.024 / +0.010 |
| class | classes / attributes-typed / relations-typed F1 | 0.752 / 0.603 / 0.494 | 0.774 / 0.608 / 0.482 | +0.022 / +0.004 / −0.012 |
| edit | changes F1 / untouched kept | 0.950 / 0.996 | 0.895 / 0.990 | −0.055 / −0.006 |
| repair | changes F1 | 0.709 | 0.648 | −0.061 |
| all 151 | strict JSON / schema-valid / lint-clean | 0.974 / 0.960 / 0.907 | 0.974 / 0.967 / 0.894 | 0.000 / +0.007 / −0.013 |
| class | lint-clean | 0.841 | 0.750 | −0.091 |
| use case | lint-clean | 0.886 | 1.000 | +0.114 |

Reading: at 500 records the 4B model generates as well as the 8B (use case and class F1 within ±0.03, the same 4
class answers cut at 6144 tokens, on different records). The 8B model is clearly better only on the tasks that modify
an existing diagram: edit (−0.055) and repair (−0.061) for 4B. Lint cleanliness moves in both directions by task
(class worse, use case better), so it does not favour either size. The 4B adapter is 132 MB vs 175 MB; on the HF
worker it was not faster to evaluate. One seed per arm: no C7 noise estimate yet, so differences of a few points are not
evidence.

### C2 data: 500 vs all 1339 train records (same recipe, 2 epochs each)

| Slice | Metric | n500 | all (v1) | Δ |
|---|---|---|---|---|
| use case | useCases / actors / relations-typed F1 | 0.606 / 0.872 / 0.522 | 0.615 / 0.880 / 0.546 | −0.009 / −0.008 / −0.024 |
| class | classes / attributes-typed / relations-typed F1 | 0.752 / 0.603 / 0.494 | 0.810 / 0.651 / 0.608 | −0.058 / −0.048 / −0.114 |
| edit | changes F1 / untouched kept | 0.950 / 0.996 | 0.953 / 0.997 | −0.003 / −0.002 |
| repair | changes F1 | 0.709 | 0.783 | −0.074 |
| all 151 | strict JSON / schema-valid / lint-clean | 0.974 / 0.960 / 0.907 | 0.993 / 0.993 / 0.921 | −0.020 / −0.033 / −0.013 |
| class | strict JSON | 0.909 (4 cut at 6144 tokens) | 1.000 | −0.091 |

Reading: more data helps most where the answer is longest and most structured (class relations, repair); use case and
edit barely move. All 4 truncated answers are class records (test lines 24, 38, 44, 48: the model repeats until the
token limit), which explains the class format drop. One training seed per arm and 44 class records: without C7 there is
no noise estimate, so small differences (use case, edit) are not evidence of an effect.

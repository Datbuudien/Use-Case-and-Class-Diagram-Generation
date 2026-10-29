# W10 — AI track: ablation study, final handoff

**Outcome (2026-10-28, C7 added 2026-10-29):** the W10 ablation is closed, with **6 of 7 cells reported**. The final tables are in
[`ml/eval/reports/final.md`](../../ml/eval/reports/final.md); every number there is regenerated and checked by
[`ml/eval/reports/final_tables.py`](../../ml/eval/reports/final_tables.py). **C6** has no numbers: it is blocked, there is no
paraphrase data.

Nothing was rescored with changed code in W10.4. W10.4 collected, verified and wrote up the outputs of W10.2 and
W10.3, and then the optional C7 run (trained and predicted on Kaggle 2026-10-28/29 with the W10.2 notebooks).

## 1. Cell status

| Cell | Varies | Baseline → treatment | State | Handoff |
|---|---|---|---|---|
| C1 size | base model | 8B n500 → 4B n500 | **reported** | [W10.2](W10.2-AI.md) |
| C2 data | train set | 8B n500 → 8B all (v1, reused) | **reported** | [W10.2](W10.2-AI.md) |
| C3 quant | weights | F16 → q4_k_m (re-quantised), Ollama | **reported** | [W10.3](W10.3-AI.md) |
| C4 stages | generation | two-stage → one-stage, demo q4_k_m | **reported** | [W10.3](W10.3-AI.md) |
| C5 repair | repair rounds | 0 → 2, demo q4_k_m | **reported** | [W10.3](W10.3-AI.md) |
| C6 augment | train set | 8B n500 → 8B n500 + paraphrase | **missing: blocked** (no training set) | [W10.1](W10.1-AI.md) §4 |
| C7 seed | training seed | 3407 → 3408 (8B n500) | **reported** (optional) | [W10.2](W10.2-AI.md), this file |

## 2. What `final.md` contains

- **Runs:** factors, PROMPT_VERSION 1.2.0 and protocol 1.0.0 per run, decoding and its seed.
- **Missing cells:** marked explicitly, with no estimate in their place.
- **Per cell:**
  - the headline metrics of the protocol with Δ = treatment − baseline;
  - a 95 % paired bootstrap CI (test records, 10,000 resamples, seed 3407);
  - the resources used;
  - labelled post-hoc sensitivity rows: edit without line 101, and class without records cut at 6144 tokens in
    either arm.
- **Repeats:** identical-prompt agreement between Ollama runs, and the HF environment checks.
- **Seed noise floor:** the C1 and C2 differences next to the C7 seed difference, row by row, with the frozen rule
  of `matrix.json` (within / larger).
- **Hashes:** test suite, train and validation sets, and frozen code (all recomputed and equal); base models,
  adapters and GGUF files; every prediction file.
- **GPU hours** per session, with a link to the file each one is read from.
- **Commands:** the exact scoring commands, and the Kaggle notebooks and inputs actually used.

How it links: each run column links to a rescored result record in
[`ml/eval/reports/final/runs/`](../../ml/eval/reports/final/runs/), and a `Source key` column names the JSON path of
the number. Each cell also links to its two frozen run configs and the raw run folder. The raw folders stay
git-ignored, as the owner decided for test predictions on 2026-10-20.

## 3. Results in one line per cell

Read the conditions in `final.md` before quoting any of these: one training seed per arm, and the CIs only cover
test sampling.

- **C1:** at 500 records the 4B model generates on par with the 8B model (all generation CIs contain 0); 8B is
  better on edit changes F1 (−0.055 for 4B, CI excludes 0).
- **C2:** more data raises class relations-typed F1 (+0.114; +0.091 without the 4 cut n500 answers). The class-entity
  gap comes from those 4 cut answers. Data size and steps change together by design.
- **C3:** q4_k_m vs F16 changes headline generation F1 by at most 0.022 (CIs contain 0), lint-clean by −0.033, and
  edit changes F1 by −0.034 without line 101 (−0.285 with it).
- **C4:** one-stage makes all 44 class answers schema-invalid. Entity F1 differences have CIs containing 0.
- **C5:** repair raises lint-clean (+0.078 overall) and does not raise any content F1. The edit gain comes from line
  101.
- **C7:** changing only the training seed moves class relations-typed F1 by −0.073, CI [−0.126, −0.015], and
  unseen-domain classes by −0.090. A CI that excludes 0 is therefore not enough on its own for a trained factor.
  Against this floor:
  - C1's edit gap (−0.055 vs −0.033) survives the frozen rule, while its generation F1 rows stay within;
  - C2's relations gain (+0.114 vs −0.073; +0.091 vs −0.069 without cut answers) survives, by a modest margin.

  It is one seed pair, a single draw of the seed difference.

## 4. Verification done in W10.4

`py reports/final_tables.py --check` (in `ml/eval`) passed on 2026-10-29 (`9 scored runs, 6 cells, raw rescoring
done -> OK`). It checks that:
- rescoring all 8 runs from their raw predictions reproduces each stored `result.json` field for field;
- the prediction sha256s match and `check_result` passes;
- per-record rows re-aggregate to every slice;
- the hashes of the dataset and the frozen code equal `protocol.json`;
- the tables and snapshots are byte-identical to the recomputation.

Further checks:
- `--check --snapshots-only` (a clone without the runs) passes.
- Changing one number in `final.md`, or one value in a snapshot, makes both modes fail (repeated on 2026-10-29 with
  a C7 number).
- The bootstrap reproduces the earlier hand analysis of C2 (class relations on 40 records: +0.091 [+0.049, +0.134]).
- The eval test suite passes (127/127), and ruff is clean for `final_tables.py`.

## 5. Open items

1. **C7 is done.** It is collected with `py finetune/runs/w10/collect.py w10-8b-n500-nf4-s3408 --train … --eval …`.
   Measured 6.78 GPU h against 7.06 planned: train 3.69 h in 2 sessions, eval 3.10 h in 2 sessions (one worker hit the
   2.6 h session stop at 69/76 records). The run kept checkpoint-126; its baseline kept checkpoint-124, by the same
   rule. W10 total: 25.32 GPU h + 0.22 CPU h.
2. **C6** needs a data-pipeline session that builds `uml-v1.1.0-n500-para` under
   `protocol.trainSets.v1.1-n500-para.requires` and freezes its hash.
3. **The Ollama collect script** (`ml/eval/runs/w10/collect_ollama.py`) is still in the git-ignored run folder: this
   session could only write to `ml/eval/reports` and `docs/handoff`. `final.md` does not depend on it, but
   re-collecting a Kaggle output from git does. Move it next to `uml_eval` in a session that may edit the eval code.
4. **Sign convention:** `ml/finetune/runs/w10/README.md` gives C2 as n500 − all (negative numbers). `final.md` uses
   treatment − baseline, so the same differences appear as positive numbers. The README was read-only here.
5. **Run configs of C3** still name the inputs planned at freeze time. `final.md` §8 and [W10.3](W10.3-AI.md) §7
   describe what actually ran.

## 6. Files

- `ml/eval/reports/final.md` (new): the final report; the tables are generated, the prose is hand-written.
- `ml/eval/reports/final_tables.py` (new): rescoring, bootstrap, rendering, `--check` / `--snapshots-only`.
- `ml/eval/reports/final/runs/*.json` (new, 9 files): result records rescored from the raw runs (numbers only, with
  repository-relative prediction paths).
- `ml/eval/reports/final/derived.json` (new): per-cell CIs, sensitivity rows, agreement counts, GPU hours, hashes.
- `ml/finetune/runs/w10/w10-8b-n500-nf4-s3408/train/*.json` (new, 6 files): the C7 training records written by
  `collect.py` (sessions, train log, versions, length stats, sanity, artifact hashes).
- `docs/handoff/W10-AI.md` (this file).

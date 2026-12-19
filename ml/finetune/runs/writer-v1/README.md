# Writer v1 — Qwen3-4B QLoRA requirements writer on writer-v1.0.0

The writer turns what a user types into a requirements text of the kind the fine-tuned UML model learned from. Inputs
(a very short request, a short request with a few details, or a very short request with answers to clarifying
questions) are synthetic; targets are the real requirements texts of `uml-v1.1.0`.

| Item | Value |
|---|---|
| Dataset | `writer-v1.0.0` (`ml/data-pipeline`, `python -B -m pipeline writer release`; section "Requirements writer pairs" of its README): train 1,016 pairs from 406 sources (406 short, 406 detailed, 204 short+answers), validation 113 from 45 sources (45 / 45 / 23); test split not used |
| Prompt | `ml/prompts/writer_ft.json` `writer-ft-1.0`, sha256 `e0a0c4db91693ae65398cc62eb83d016cba920689edd54bd4e244fb72da0afd7` (LF bytes); same `<request>`/`<answers>` layout and escaping as the web writer's draft prompt; no few-shot; thinking off |
| Notebook | `ml/finetune/kaggle_train_writer_v1.ipynb`, written by `make_notebook.py` (`--check` keeps it in step) |
| Base model | `unsloth/Qwen3-4B-unsloth-bnb-4bit`, LoRA r 16 / alpha 32 on all linear projections |
| Optimisation | 3 epochs, batch 1 × grad accum 8 (127 steps per epoch), lr 2e-4 cosine, warmup 3 %, weight decay 0.01, adamw_8bit, seed 3407; loss on the answer only; validation loss at the end of every epoch, the best epoch is kept |
| Lengths | measured with the Qwen3 tokenizer and the training chat template (`measure_lengths.py` → `length_stats_local.json`): longest record 842 tokens, longest answer 582, train 516,904 tokens per epoch → `MAX_LEN` 1024, `num_predict` 896, `num_ctx` 2048 (twice the longest training prompt + `num_predict`) |
| Export | GGUF Q4_K_M by llama.cpp b11681 (the build of the v1 demo GGUF) + `Modelfile` for the Ollama tag `uml-writer-qwen3-4b:v1` (temperature 0, no repeat penalty, stop `<|im_end|>` / `<|im_start|>`; every request must send `think: false`) |

## Why 4B

In use the writer sits next to the two Qwen3-8B models of the Kaggle serving notebook (the fine-tuned UML model and
the base `qwen3:8b`), one per T4, about 9 GiB each with their context. The 4B writer in Q4_K_M is about 2.5 GB, and
with `num_ctx` 2048 its KV cache is about 0.3 GB per parallel request, so it fits on a 15 GB T4 beside an 8B model where a third 8B would
not. It decodes roughly twice as fast as the base 8B writer (half the weights read per token), and its prompt is about
150 tokens because it needs no example.

What would change the choice:
- validation drafts that leave out or invent facts, change language, or do not have the targets' structure: train
  Qwen3-8B the same way and serve it in place of the base writer;
- measured VRAM on the serving notebook that does not fit: a smaller `num_ctx`, or Qwen3-1.7B if its drafts are as good;
- the W15.4 comparison: if diagrams drawn from the 4B writer's texts are worse than from the base 8B writer's, the size
  (not the data) is the first thing to change.

## Kaggle steps

1. **Dataset.** Kaggle → Datasets → New Dataset, private, name `writer-v1-0-0`; upload the four files of
   `ml/data-pipeline/datasets/writer-v1.0.0/`: `train.jsonl`, `validation.jsonl`, `writer_ft.json`, `manifest.json`
   (`report.md` may be added; it is optional).
2. **Notebook.** Kaggle → Code → New Notebook → File → Import Notebook → `ml/finetune/kaggle_train_writer_v1.ipynb`.
   Settings: Accelerator **GPU T4 x2**, Internet **On**. Add Input → Your Datasets → `writer-v1-0-0`.
3. **Run.** Save Version → **Save & Run All (Commit)**. The first minutes print the dataset check, the environment
   (`torch 2.11.0+cu128`, `xformers 0.0.35`) and `resume from: None`; then one line per 10 steps with the minutes left.
4. **Time.** About 1.2 h of training (516,904 tokens per epoch × 3 at an estimated 350 tokens/s on one T4; the W10 4B
   run measured 466 tokens/s on 3k-token records) plus about 0.5 h for installs, evaluation, five drafts and the GGUF:
   **about 1.7 h**, one session. The log ends with `TRAINING COMPLETE`, then `GGUF READY` and `DONE`.
   `PARTIAL RUN` (not expected): add that version's output as an input and Save & Run All again.
5. **Download** from the version's Output into this folder: `train_log.json`, `sessions.json`, `versions.json`,
   `length_stats.json`, `val_drafts.json`, `gguf.json`, `artifacts.json`, `Modelfile`. The adapter and the GGUF stay on
   Kaggle (the serving notebook reads them from this output).
6. **Read:** `py ml/finetune/runs/writer-v1/summarize.py` prints the loss per epoch, the five validation drafts next to
   their targets with word counts, and the GGUF record (also written to `summary.md`).

`val_drafts.json` and `summary.md` hold dataset texts and stay out of git (`ml/finetune/.gitignore`), as the datasets do.

## Files

- `measure_lengths.py`: token lengths of the release as the notebook encodes them; writes `length_stats_local.json`.
- `make_notebook.py`: writes the notebook from the measured limits and the prompt's sha256; `--check`.
- `summarize.py`: reads the downloaded outputs.

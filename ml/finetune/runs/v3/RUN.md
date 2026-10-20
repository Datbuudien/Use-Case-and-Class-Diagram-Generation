# Fine-tune run v3 — Qwen3-8B QLoRA on uml-v1.2.0

**Status: prepared, not started** (2026-10-20). Nothing below the "Results" heading exists yet.

Why: the W8 gate (`ml/eval/reports/w8-v3-decision.json`) returned `v3-required` — lint pass before repair 34/46 =
73.9 % < 85 % on real product jobs. W8-AI.3 released `uml-v1.2.0` with targeted data for those failure families.
There is no v2: `ft-v1.md` found no need for it, so the comparison is v1 (demo model) against v3.

## Recipe (frozen, identical to v1)

| Item | Value |
|---|---|
| Notebook | `ml/finetune/kaggle_train_uml_v1_2.ipynb`, built from `kaggle_train_uml_v1_1.ipynb`: cells for model, tokenisation, loss masking and `TrainingArguments` are byte-identical except `output_dir` |
| Base model | `unsloth/Qwen3-8B-unsloth-bnb-4bit`, LoRA r 16 / alpha 32 / dropout 0, all linear projections |
| Optimisation | 2 epochs, batch 1 × grad accum 8, lr 2e-4 cosine, warmup 3 %, weight decay 0.01, adamw_8bit, seed 3407, eval + save every half epoch, best eval loss kept |
| Libraries | pinned to the v1 run: unsloth 2026.10.6, unsloth_zoo 2026.10.6, transformers 5.16.1 (v1 used `-U`, which would now pull newer ones) |
| Dataset | `uml-v1.2.0`: train 1625 / validation 177 / test 151 (test.jsonl sha256 `25f3aa59…`, byte-identical to uml-v1.1.0); train.jsonl `764fcf6c…`, validation.jsonl `3d55db68…`, manifest.json `5ef1ac19…` |
| Changes for length only | checkpoints in `/kaggle/working/ckpt` + resume from an earlier output (same optimiser, scheduler, RNG and data order); the 10 h stop of v1 is unchanged |

Expected size, measured locally with the adapter's tokenizer and chat template (the same script reproduces v1's
`length_stats.json` exactly): train 5,350,967 tokens per epoch (× 1.22 of v1), longest record 6869, none over 8192.
408 optimizer steps (204 per epoch), eval at 102/204/306/408, 12 warmup steps. At v1's speed this is ≈ 10.5 h of
training: the first session stops at the 10 h limit (≈ step 380) with `PARTIAL RUN`, the second finishes in ≈ 1–1.5 h.

## Owner steps (Kaggle)

1. **Dataset**: upload the 5 files of `ml/data-pipeline/datasets/uml-v1.2.0/` as a new private Kaggle dataset
   `uml-v1-2-0`.
2. **Train**: new notebook from `kaggle_train_uml_v1_2.ipynb`; GPU T4 x2, Internet on, input `uml-v1-2-0`;
   Save Version → Save & Run All. If the log ends with `PARTIAL RUN`: Add Input → this notebook's output (that
   version), Save & Run All again, until `TRAINING COMPLETE`.
3. **Evaluate**: new notebook from `kaggle_eval_uml_v1_2.ipynb`; inputs `uml-v1-2-0`, the v1 training output
   (version 4, `lora-uml-v1.1/`) and the final v3 training output (`lora-uml-v1.2/`); Save & Run All (≈ 4 h; v3 on
   GPU 0 and v1 again on GPU 1, same worker as the v1 evaluation).
4. **Download** into the repo:
   - training output: `train_log.json`, `sessions.json`, `versions.json`, `length_stats.json`, `sanity.json` →
     `ml/finetune/runs/v3/`; `lora-uml-v1.2/` → `ml/finetune/lora-uml-v1.2/` (git-ignored);
     `uml-qwen3-8b-v1.2-q4_k_m.gguf` → `Web/infra/ollama/models/` (git-ignored);
   - eval output: everything → `ml/eval/runs/v3/`.
5. **Product replay** (same platform, same serving, one model after the other). Kaggle draft session from
   `ml/eval/kaggle_serve_v1_v3.ipynb` (inputs: v1 training output version 4 + final v3 training output), Run All, copy
   the URL. Then in `Web/`, with `npm run stack:up` running and nobody else using it, for `TAG` = `uml-qwen3-8b:v1.1`
   then `uml-qwen3-8b:v1.2`:
   ```powershell
   # in Web/, once per model: $TAG = 'uml-qwen3-8b:v1.1'; $RUN = 'v1'   then   $TAG = 'uml-qwen3-8b:v1.2'; $RUN = 'v3'
   docker compose -f infra/docker-compose.yml --env-file infra/.env exec -T redis sh -c "redis-cli --scan --pattern 'litellm.cache:*' | xargs -r redis-cli del"
   npm run model:url -- <URL> --model $TAG
   $env:OLLAMA_HOST = '<URL>'; npm run ollama:create -- --smoke-only --name $TAG    # also loads the model
   $start = (Get-Date).ToUniversalTime().ToString('s')
   npm run load:ai -w e2e -- --label "$($TAG.Replace(':', '-'))-w8" --config kaggle-t4-tunnel
   $end = (Get-Date).ToUniversalTime().ToString('s')
   $env:DATABASE_URL = 'postgresql://ai_svc:<AI_DB_PASSWORD>@localhost:5432/uml'
   py services/ai/scripts/export_jobs.py --since $start --until $end --out "../ml/eval/product/exports/replay-$RUN.jsonl"
   # in ml/eval/, with the job count export_jobs.py printed:
   py -m uml_eval product-import --export "product/exports/replay-$RUN.jsonl" --expect-jobs <n>
   ```
6. Hand the two import ids back; the decision is then `py -m uml_eval decide-model` (rule fixed in
   `ml/eval/uml_eval/model_decision.py` before v3 existed).

## Results

_Not run yet._

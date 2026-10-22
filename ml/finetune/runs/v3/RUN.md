# Fine-tune run v3 — Qwen3-8B QLoRA on uml-v1.2.0

**Status: complete** (2026-10-20/22). **Decision: not adopted — v1 stays the demo model** (`ml/eval/reports/w8-model-decision.md`).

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
training (estimate; the actual run took 9.67 h and finished in one session, see Results).

## Owner steps (Kaggle)

1. **Dataset**: upload the 5 files of `ml/data-pipeline/datasets/uml-v1.2.0/` as a new private Kaggle dataset
   `uml-v1-2-0`.
2. **Train**: new notebook from `kaggle_train_uml_v1_2.ipynb`; GPU T4 x2, Internet on, input `uml-v1-2-0`;
   Save Version → Save & Run All. If the log ends with `PARTIAL RUN`: Add Input → this notebook's output (that
   version), Save & Run All again, until `TRAINING COMPLETE`.
3. **Evaluate**: new notebook from `kaggle_eval_uml_v1_2.ipynb`; inputs `uml-v1-2-0`, the v1 training output
   (version 4, `lora-uml-v1.1/`) and the final v3 training output (`lora-uml-v1.2/`); Save & Run All (≈ 4 h; v3 on
   GPU 0 and v1 again on GPU 1, same worker as the v1 evaluation).
4. **Download** only the small records (the adapter and the GGUF stay on Kaggle; the eval and serve notebooks read
   them as inputs, and `artifacts.json` holds their sha256):
   - training output: `train_log.json`, `sessions.json`, `versions.json`, `length_stats.json`, `sanity.json`,
     `artifacts.json` → `ml/finetune/runs/v3/`;
   - eval output: `preds-ft-v3.jsonl`, `preds-ft-v1.jsonl`, `eval-gpu0.log`, `eval-gpu1.log`, `eval_summary.json`,
     `versions.json` → `ml/eval/runs/v3/` (scored locally).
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
   $pw = ((Get-Content infra/.env | Select-String '^AI_DB_PASSWORD=').Line -replace '^AI_DB_PASSWORD=', '')
   $env:DATABASE_URL = "postgresql://ai_svc:$pw@localhost:5432/uml"
   .venv\Scripts\python.exe services/ai/scripts/export_jobs.py --since $start --until $end --out "../ml/eval/product/exports/replay-$RUN.jsonl"
   # in ml/eval/, with the job count export_jobs.py printed:
   py -m uml_eval product-import --export "product/exports/replay-$RUN.jsonl" --expect-jobs <n>
   ```
6. Hand the two import ids back; the decision is then `py -m uml_eval decide-model` (rule fixed in
   `ml/eval/uml_eval/model_decision.py` before v3 existed).

## Results

Training (from the notebook log of the committed Kaggle version; the downloaded `train_log.json` and
`sessions.json` hold the same numbers):

| Item | Value |
|---|---|
| Platform | Kaggle, Tesla T4 (1 of 2 GPUs used), 14.56 GB, fp16; unsloth 2026.10.6, transformers 5.16.1, torch 2.11.0+cu128, Triton 3.6.0, Python 3.13 |
| Data | train 1625 kept / 0 dropped, p50/p90/p99/max 3041/4905/6330/6869 tokens, 5,350,967 tokens; validation 177, 591,876 tokens (equal to the local measurement) |
| Steps | 408/408 in one session (no resume needed), 204 per epoch, eval every 102; 43,646,976 trainable parameters (0.53 %) |
| Result | train loss 0.0631; best eval loss **0.0655 at checkpoint 408** (last) — v1: 0.0673 / 0.0684 on its own validation split, so not directly comparable |
| Time | train 34,818 s (9.67 h); whole notebook 36,366 s (10.09 h) |
| Sanity (1 test record per task, greedy) | usecase, class, edit, repair: valid JSON = True |
| GGUF | `uml-qwen3-8b-v1.2-q4_k_m.gguf` (llama.cpp b11734, q4_k_m), stays in the Kaggle output |

This version predates the `artifacts.json` cell: adapter hashes come from `adapters.json` of the evaluation notebook,
GGUF hashes from the serve notebook log.

LoRA adapter `lora-uml-v1.2/` (Kaggle output, read by the evaluation notebook): adapter_model.safetensors sha256
`66095e250982c2e0f54acffba71dca259cca98f01ecfff61e04f2b345e565d22` (174,655,536 bytes). The same run read v1's
adapter as `40c3f3f24b191cc0e7bd6696236f5ba64ca33395239634c11a93ca52da2fdc13`, equal to `runs/v1/RUN.md`.

GGUF `uml-qwen3-8b-v1.2-q4_k_m.gguf` (Kaggle output, hashed by `kaggle_serve_v1_v3.ipynb` as served): sha256
`2323f1052c2496b5cdb9ca8529bd0655194964d933afda89841c95233b1f3a8f` (5,027,784,192 bytes). The same session served
v1's GGUF as `2d914a6dd750884c07af85a25bd693c431eefd74c21fd52f30ead3be28a20f2f`, equal to `runs/v1/RUN.md`.

Evaluation (`kaggle_eval_uml_v1_2.ipynb`, one session, 2 × T4, 3.67 h; same library versions as training):
v3 151/151 answered, 151 strict JSON, 0 truncated, 78.5 s/record; v1 (rerun on GPU 1) 151/151, 150 strict JSON,
0 truncated, 82.6 s/record. Scoring: `ml/eval/runs/v3/`, `ml/eval/reports/w8-model-decision.*`.

Test split scored locally (`py -m uml_eval score-release`, release uml-v1.2.0 = same test as v1.1.0;
`ml/eval/runs/v3/report-ft-{v1,v3}.json`). The v1 rerun is byte-identical to the original v1 predictions (151/151
outputs), so the session reproduces v1 exactly; v3 answers 100 of 151 records differently.

| Model | Schema | Lint clean | Actor / UC / UC-rel F1 | Class / Enum / Attr(typed) / Method / Class-rel F1 | Edit change F1 | Repair fix F1 |
|---|---|---|---|---|---|---|
| v1 | 150/151 | 139/151 | 88.0 / 61.5 / 54.6 | 81.0 / 87.2 / 65.1 / 59.6 / 60.8 | 95.3 | 78.3 |
| v3 | 151/151 | 143/151 | 87.9 / 63.3 / 54.2 | 82.6 / 88.8 / 65.7 / 60.0 / 59.9 | 95.0 | 78.3 |

Paired lint clean: v3 only 6, v1 only 2. Lint codes left: v1 enum-dependency 6, orphan-usecase 2, inheritance-kind 2,
enum-relation 2, + 3 singles, 1 non-JSON; v3 enum-dependency 4, composition-whole 3 (new), orphan-usecase 1,
enum-relation 1, + 4 singles. Every test-split check of `decide-model` passes; the product-replay checks are pending.

Product replay (2026-10-22, `kaggle_serve_v1_v3.ipynb` + `Web/e2e/load/ai-latency.ts`, one model after the other):
v3 22/22 jobs succeeded (v1 20/21), steps clean after repair 28/33 (v1 21/31), unrequested deletes 1/11 (v1 4/10);
but steps clean before repair 18/33 (v1 19/31; paired 7 vs 8), generate p50 113.8 s vs 82.2 s, tokens per generate
job 11,130 vs 8,573 — v3's GGUF writes malformed keys (`"return:Type"`, out-of-enum constraint category) that cost
repair rounds. Fails 3 checks of `decide-model` → **keep v1**.

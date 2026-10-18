# Fine-tune run v1 — Qwen3-8B QLoRA on uml-v1.1.0

| Item | Value |
|---|---|
| Date | 2026-10-16/17 |
| Platform | Kaggle, Tesla T4 (1 of 2 GPUs used), 14.56 GB VRAM, fp16 (no bf16) |
| Stack | Unsloth 2026.10.6, transformers 5.16.1, torch 2.11.0+cu128 |
| Notebook | `ml/finetune/kaggle_train_uml_v1_1.ipynb` (Kaggle version 4) |
| Base model | `unsloth/Qwen3-8B-unsloth-bnb-4bit` |
| Dataset | `uml-v1.1.0` (Kaggle dataset `uml-v1-1-0`): train 1339, validation 149; test not loaded |
| Sequence length | 8192; longest record 6869 tokens, 0 dropped; train p50/p90/p99 = 2990/4905/6239 tokens; 4,385,183 train tokens per epoch |
| LoRA | r 16, alpha 32, dropout 0, all linear projections; 43,646,976 trainable of 8,234,382,336 (0.53%) |
| Optimisation | 2 epochs, 336 steps, batch 1 × grad accum 8, lr 2e-4 cosine, warmup 3% (10 steps), weight decay 0.01, adamw_8bit, seed 3407 |
| Loss | completion only (assistant IR JSON); chat template with thinking disabled |
| Result | train loss 0.0673; best eval loss 0.0684 at checkpoint 336 (last), evaluated every 84 steps |
| Time | train 31,061 s (8.63 h); whole notebook 9.01 h |
| Sanity (1 test record per task, greedy) | usecase, class, edit, repair: valid JSON = True |
| Artifacts (Kaggle output) | `lora-uml-v1.1/` (adapter), `uml-qwen3-8b-v1.1-q4_k_m.gguf` (llama.cpp b11681, q4_k_m), `train_log.json`, `sanity.json`, `length_stats.json` |

LoRA adapter (`lora-uml-v1.1/`, not in git: Kaggle output of the training notebook, version 4): adapter_model.safetensors sha256 `40c3f3f24b191cc0e7bd6696236f5ba64ca33395239634c11a93ca52da2fdc13` (174,655,536 bytes).

GGUF sha256: `2d914a6dd750884c07af85a25bd693c431eefd74c21fd52f30ead3be28a20f2f` (5,027,784,192 bytes).

Eval loss by step: 84 → 0.0789, 168 → 0.0710, 252 → 0.0696, 336 → 0.0684. Train loss: step 10 0.258, step 30 0.090, steps 310–330 0.04–0.05.
Sanity exact match with the reference: edit and repair yes; usecase and class no (still valid JSON; generation is scored with F1 metrics).
Full evaluation on the test split: `ml/eval/reports/ft-v1.md` (2026-10-17).

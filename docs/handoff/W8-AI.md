# W8 — AI track: product failures, targeted data v3, final model decision

**Status (2026-10-20): v3 is prepared, not trained yet. The demo model stays `uml-qwen3-8b:v1.1` until the
decision below says otherwise.** Nothing in the web stack changes in this part.

## 1. Product evidence (W8-AI.1, W8-AI.2)

- Export of 142 finished jobs (`Web/services/ai/scripts/export_jobs.py`), imported and classified by
  `py -m uml_eval product-import`: 32 real-model jobs (11 requirement texts generated + 1 edit instruction on each
  result), the rest mock/test jobs that never count.
- Gate (`ml/eval/reports/w8-v3-decision.json`): fallback 0/32; lint pass before repair **34/46 = 73.9 %** < 85 %
  → **v3 required**. Main families: unrequested deletes in edits (6/14), dangling relation after an edit (4/14),
  orphan use case in generation (4/18), enum relation / unknown type in class diagrams (1/14 each).

## 2. Targeted data (W8-AI.3)

- Release `uml-v1.2.0` = `uml-v1.1.0` + 314 targeted records: train 1625 / validation 177 / test 151.
- The test split is byte-identical to v1.1.0 (sha256 `25f3aa59…`), so v1 and v3 are scored on the same records.

## 3. Fine-tune v3 (W8-AI.4) — ready to run

- There is no v2 (`ft-v1.md` found it unnecessary): the comparison is **v1 (demo) vs v3**.
- `ml/finetune/kaggle_train_uml_v1_2.ipynb`: the v1 recipe unchanged (Qwen3-8B 4-bit, LoRA r16/α32, 2 epochs,
  lr 2e-4 cosine, batch 8, seed 3407, completion-only loss, thinking off); v1 library versions pinned; checkpoints
  kept so the ≈ 10.5 h run can resume in a second Kaggle session. Steps and expected sizes: `ml/finetune/runs/v3/RUN.md`.
- `ml/finetune/kaggle_eval_uml_v1_2.ipynb`: v3 and v1 answer the 151 test records in the same session with the
  v1 evaluation worker (greedy, stored prompts, one attempt).
- `ml/eval/kaggle_serve_v1_v3.ipynb`: both tags on one Kaggle T4 for the product replay (`npm run load:ai`), one
  model after the other, response cache cleared, then `export_jobs.py` + `product-import` per replay.

## 4. Decision rule (fixed before v3 exists)

`py -m uml_eval decide-model` switches to v3 only if every check passes:
- test split: extra-text/non-JSON answers not more; schema-valid and lint-clean records not fewer; no headline
  micro-F1 (actors, use cases, relations; classes, enums, typed attributes, methods, class relations; edit and repair
  changes) down by more than 2 points;
- product replay: at least 3 more steps clean before repair than v1 (paired by requirement text and step); fallback
  not higher and ≤ 10 %; succeeded jobs not fewer; unrequested deletes not more; job p50 and tokens per job (local
  model cost) ≤ 1.25 × v1.

Otherwise v1 stays and the report states which checks failed.

## 5. What the web side does with the outcome

- **keep**: nothing (Modelfile, `UML_LITELLM_MODEL` and the default tag stay on v1.1).
- **switch**: `Web/infra/ollama/Modelfile` `FROM ./models/uml-qwen3-8b-v1.2-q4_k_m.gguf`, tag `uml-qwen3-8b:v1.2`
  in `ollama-create.mjs` / `set-model-url.mjs` defaults and the commented `UML_LITELLM_MODEL` example; prompts,
  `PROMPT_VERSION`, IR schema and Modelfile parameters are unchanged, so no service code changes.

## 6. Open

- Kaggle runs (train ≈ 11.5 GPU h over two sessions, eval ≈ 4 h, replay ≈ 1 h) — owner.
- After them: `ml/eval/reports/w8-model-decision.{json,md}` and this file's final status.

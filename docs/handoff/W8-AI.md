# W8 — AI track: product failures, targeted data v3, final model decision

**Outcome (2026-10-22): v3 was trained and evaluated; it is not adopted. The demo model stays
`uml-qwen3-8b:v1.1`.** Nothing changes in `Web/infra/ollama`, the default tag or `UML_LITELLM_MODEL`.

## 1. Product evidence and gate (W8-AI.1, W8-AI.2)

- 142 exported jobs → 32 real-model jobs (11 requirement texts + 1 edit each). Gate
  (`ml/eval/reports/w8-v3-decision.json`): fallback 0/32, lint pass before repair 34/46 = 73.9 % < 85 % → v3 required.

## 2. Data and training (W8-AI.3, W8-AI.4)

- `uml-v1.2.0` = `uml-v1.1.0` + 314 targeted records; test split byte-identical (`25f3aa59…`).
- v3 = v1's recipe unchanged on uml-v1.2.0 (`ml/finetune/kaggle_train_uml_v1_2.ipynb`, `ml/finetune/runs/v3/RUN.md`):
  408 steps in 9.67 h on one T4, eval loss 0.0655; adapter `66095e25…`, GGUF `2323f105…`. There is no v2.

## 3. Comparison (`ml/eval/reports/w8-model-decision.md`)

Rule fixed before v3 existed (`py -m uml_eval decide-model`): switch only if every check passes.

| | v1 | v3 |
|---|---|---|
| Test split: schema valid / lint clean, no repair | 150 / 139 of 151 | **151 / 143** |
| Test split: headline F1 | — | within ±2 points of v1 everywhere (class +1.6, enum +1.6, use case +1.8) |
| Replay: succeeded jobs | 20 / 21 | **22 / 22** |
| Replay: steps clean before repair | 19 / 31 | 18 / 33 (paired 7 vs 8: **fail**) |
| Replay: unrequested deletes in edits | 4 / 10 | **1 / 11** |
| Replay: generate job p50 / tokens per job | 82.2 s / 8,573 | 113.8 s / 11,130 (**fail**, > 1.25×) |

v3 learned what the targeted data taught (test split), but its GGUF writes malformed JSON keys on the replay
(`"return:Type"`, out-of-enum constraint category) that cost repair rounds. The same model through its adapter is
151/151 schema valid, so the GGUF (conversion with a newer llama.cpp, or quantisation) is the likely cause.

## 4. Platform fixes found by the replay

- **`ai.job_steps.outcome` VARCHAR(16)** could not hold `accepted-with-warnings`: every job applied with mild lint
  warnings failed as `internal` on Postgres. Fixed: migration `0007_step_outcome_length` (32) + tests. Rebuild the
  `ai` image; the migration runs at start-up.
- Replays must recreate the LiteLLM container after purging `litellm.cache:*`: it also caches in process memory.

## 5. Open (web side)

- An edit whose repair returns the unchanged diagram succeeds with an empty change set (no error shown); errors
  inherited from the base diagram send edits to repair, and repair prompts carry no edit instruction, so the
  repair cannot restore the requested change.
- Optional AI follow-up: score v3's GGUF on the test split through Ollama; if the conversion is at fault, re-export
  with llama.cpp b11681 and replay; switch only if `decide-model` passes.

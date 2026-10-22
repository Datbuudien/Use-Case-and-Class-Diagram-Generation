# W8 — final model decision: v1 (demo) vs v3 (uml-v1.2.0)

**Decision: keep v1 (`uml-qwen3-8b:v1.1`) as the demo model.** v3 is better on the frozen test split, but on the
product replay it is not clearly better: it fails 3 of the pre-registered checks (net steps clean before repair,
generate job p50, generate tokens per job). The rule (`uml_eval/model_decision.py`, `DECISION_VERSION` 1) was fixed
on 2026-10-20 before v3 existed and was not changed afterwards.

| Item | Value |
|---|---|
| Models | v1: Qwen3-8B QLoRA on uml-v1.1.0 (`ml/finetune/runs/v1/RUN.md`) · v3: same recipe on uml-v1.2.0 (`ml/finetune/runs/v3/RUN.md`); there is no v2 |
| Test split | 151 records, byte-identical in uml-v1.1.0 and uml-v1.2.0 (`25f3aa59…`); both models generated in one Kaggle session (`kaggle_eval_uml_v1_2.ipynb`, greedy, stored prompts, one attempt) |
| Product replay | `Web/e2e/load/ai-latency.ts`: the 11 sample requirement texts + 1 edit ("Add an Administrator actor…") per text, through the running platform; both GGUFs served by one Kaggle T4 (`kaggle_serve_v1_v3.ipynb`), one model after the other, LiteLLM cache purged and recreated before each |
| Raw data | `runs/v3/preds-ft-{v1,v3}.jsonl`, `runs/v3/report-ft-{v1,v3}.json`; imports `product/imports/df3bacea1dc69e6d` (v1, 21 jobs) and `f5aa7d67a4ca765c` (v3, 22 jobs) — git-ignored |

## Test split (`score-release`)

The v1 rerun is byte-identical to the original v1 predictions (151/151), so the session reproduces v1 exactly.

| | v1 | v3 |
|---|---|---|
| Schema valid / lint clean (no repair) | 150 / 139 | **151 / 143** |
| Lint clean: class / edit | 81.8 % / 92.7 % | **88.6 % / 95.1 %** |
| Use case: actor / use case / relation F1 | 88.0 / 61.5 / 54.6 | 87.9 / **63.3** / 54.2 |
| Class: class / enum / attr / method / relation F1 | 81.0 / 87.2 / 65.1 / 59.6 / 60.8 | **82.6 / 88.8 / 65.7 / 60.0** / 59.9 |
| Edit change F1 / repair fix F1 | 95.3 / 78.3 | 95.0 / 78.3 |
| s/record (T4, batched) | 82.6 | **78.5** |

Paired lint clean: v3 only 6, v1 only 2. New in v3: `composition-whole` 3. Every test-split check passes.

## Product replay (same platform, same serving)

| | v1 | v3 | Check |
|---|---|---|---|
| Succeeded jobs | 20 / 21 (sample_007: 25 use cases > 20) | **22 / 22** | pass |
| Steps clean before repair (W3 raw) | 19 / 31 | 18 / 33 | paired: v3 only 7, v1 only 8 → **fail** (needs ≥ +3) |
| Steps clean after repair | 21 / 31 | **28 / 33** | (reported) |
| Edits deleting what was not asked | 4 / 10 | **1 / 11** | pass |
| Fallback | 0 | 0 | pass |
| Generate job p50 / tokens per job | 82.2 s / 8,573 | 113.8 s / 11,130 | **fail** (1.38× / 1.30× > 1.25×) |
| Edit job p50 / tokens per job | 34.5 s / 3,976 | 36.2 s / 4,887 | pass |

Why v3 loses on the replay: its GGUF writes malformed keys in some answers — `"return:Type"` for `returnType` (4 of
11 class diagrams) and an out-of-enum constraint `category` (3 use case/edit answers). They are schema errors, so they
cost a repair round (repair rate 0.64 vs 0.27 for generate), hence the slower, costlier jobs. The same model through
its adapter (test split) is 151/151 schema valid, and v1's GGUF shows none of it, so the defect most likely sits in
v3's GGUF — its conversion (llama.cpp b11734; v1's used b11681) or its q4_k_m quantisation — not in what v3 learned.
This is an inference: v3's GGUF has not been scored on the test split.

## Evidence handling

- `decide-model` refused the v3 import: one call was a LiteLLM cache hit (job 13, an edit's repair round). The
  cache was purged and LiteLLM recreated before the run, so it came from v3's own earlier call: the repair prompt
  carries no edit instruction, so this repair request equalled the generate repair of job 12 (same requirements,
  diagram, `dup-relation` errors). The rule was not changed; instead the checks were computed on two scratch copies
  of the import — the hit counted as a normal answer with its 18 ms latency, and with the 54.2 s of the identical
  uncached request (job 12). **Both give `keep` with the same three failed checks**, so the decision does not depend
  on that call.
- Two earlier v1 replays are excluded and kept for the record: `replay-v1-before-fix0007.jsonl` (2 jobs failed
  `internal` because `ai.job_steps.outcome` was VARCHAR(16) < "accepted-with-warnings"; fixed by migration 0007) and
  `replay-v1-cachehits.jsonl` (31/36 calls from LiteLLM's in-process cache, which a Redis purge alone does not empty).

## Follow-ups (not done)

1. Score v3's GGUF on the test split through Ollama to confirm where the malformed keys come from; if it is the
   conversion, re-export from the adapter with llama.cpp b11681 (v1's) and replay again; switch only if
   `decide-model` then passes.
2. Service: an edit whose repair round answers the unchanged diagram "succeeds" with an empty change set (job 13), and
   errors inherited from the base diagram (mild lint accepted earlier) send edits to repair; repair prompts do not
   carry the edit instruction.

# Writer comparison: direct vs writer-1.1 vs fine-tuned writer — protocol

Fixed on 2026-12-03, **before any run**. The inputs are in `Web/e2e/eval/writer-ft/inputs.json`, SHA-256
`20816cea979689459825cc2b8eec4f32ad53fc7eb4e9731c103b49c09c01b342`; `run.ts` refuses to start when the file's hash is
not the one written here. Any later change to this protocol or to that file is a deviation and is reported with the
results.

## 1. Question

A user types a few words; the fine-tuned diagram model (`uml-qwen3-8b:v1.1`) was trained on full requirements texts.
Two writers can turn the few words into such a text first: the prompt writer `writer-1.1` (the base `qwen3:8b` with a
few-shot prompt and a self-check, W15.1) and the fine-tuned writer `writer-ft` (Qwen3-4B trained on 1 016 pairs
"short request → real requirements text" of `writer-v1.0.0`, W15.3). On the test split of `uml-v1.1.0`, where each
input has gold diagrams:

1. **Main question.** Does the fine-tuned writer give the diagram model a text from which it draws use case diagrams
   closer to the gold ones than the prompt writer does (`writer-1.1 → writer-ft`)?
2. Does the fine-tuned writer beat sending the short request as it is (`direct → writer-ft`)?

## 2. Setup

- Platform from this repository (`docker compose … build ai`, then `npm run stack:up`), AI service defaults: two
  repair rounds, deterministic fixes on, one worker. Each job generates both diagrams (use case, then class with the
  use case in context) with the fine-tuned model, **no review** (the API default `review: false`), no clarifying step.
- Models on one Kaggle server, GPU T4 x2, one Cloudflare tunnel (`ml/serve/kaggle_serve_ollama.ipynb`):
  `uml-qwen3-8b:v1.1` behind LiteLLM `uml-default` (alone on one T4), `qwen3:8b` behind `uml-writer` and
  `uml-writer-qwen3-4b:v1` behind `uml-writer-ft` (together on the other T4). Thinking off per request, temperature 0,
  no fallback model (no Gemini key; `uml-writer-ft` has no fallback configured at all): a fallback would show in the
  `fallbackCalls` column.
- `writer-1.1`: `AI_WRITER_PROMPT=writer-1.1`, `AI_WRITER_CHECK=true` — the product's writer since W15.1: a draft
  from `qwen3:8b` with the few-shot prompt of `services/ai/app/writer/prompts.py`, then one more call that checks it
  for repeated functions, vague split verbs and rules without the person's action (step `draft_check`); a refused draft
  is asked again once.
- `writer-ft`: `AI_WRITER_PROMPT=writer-ft-1.0` — one call to `uml-writer-ft` with `ml/prompts/writer_ft.json`
  (`writer-ft-1.0`, SHA-256 `e0a0c4db91693ae65398cc62eb83d016cba920689edd54bd4e244fb72da0afd7`, checked by the AI
  service at start-up) rendered byte for byte as in training (checked against all 1 129 records of `writer-v1.0.0`), no
  few-shot, `max_tokens` 896 (the Modelfile's `num_predict`). One attempt, no self-check: the model was trained on one
  turn, a correction turn is outside what it learned, and a greedy re-ask repeats the answer.
- The fine-tuned writer is the GGUF that `ml/finetune/kaggle_train_writer_v1.ipynb` writes (its `gguf.json` records
  the SHA-256; the results name it). What the training curves or the notebook's five validation drafts show changes
  nothing here: nothing is tuned on the test inputs.
- One seed: decoding is greedy, but GPU arithmetic may still differ between runs; each input runs once per arm.

## 3. Inputs

One very short request per use case source of the test split of `uml-v1.1.0`: **44 inputs** (31 English, 13
Vietnamese; 8 `test-seed-golden`, 16 `seen-domain`, 20 `unseen-domain`), 7–13 words (median 10).

- **Written by the W15.3 procedure, unchanged** (`ml/eval/uml_eval/writer_ft_inputs.py` calls
  `pipeline.writer_pairs`): teacher `gemini-4-hydrogen-medium` through agy 1.5.22 in print mode, the teacher prompt
  `ml/data-pipeline/writer/teacher.md` (SHA-256 `2fe944a5…`) and the filters `writer/filters.json`
  (`writer-filters-1.0`, SHA-256 `46f0ce8f…`): language, 4–15 words, no span of 8 words copied from the text, no
  software-modelling words; 6 sources of one language per call, form hints by hash. Two differences, both because the
  comparison has no clarifying step: no source was asked for answers, and only the short request is frozen (the
  detailed one was written and filtered as in W15.3 and stays in the run's files). 10 calls (177 363 tokens), 3
  pieces refused for a copied span and asked again; every source got a short request.
- **Not seen in training by either model.** The diagram model never saw the test split. The fine-tuned writer's pairs
  came from train and validation sources only (`writer_pairs.load_sources` never opens `test.jsonl`), and none of its
  inputs is one of these. `writer-1.1`'s few-shot examples are train texts.
- `inputs.json` holds ids, source ids, languages, slices, the requests and the SHA-256 of each source's requirements
  text (`goldTextSha256`) — not the gold text: `ml/data-pipeline/datasets/` is not in git. The scorer checks that hash
  against the release before it scores.

| Id  | Lang | Slice            | Words | Request                                                                 |
| --- | ---- | ---------------- | ----: | ----------------------------------------------------------------------- |
| t01 | en   | test-seed-golden |    12 | can you design an online ticket booking system for our cinema chain?    |
| t02 | en   | test-seed-golden |    11 | could you make a parking lot system for a shopping mall?                |
| t03 | en   | test-seed-golden |    10 | could you design a reservation system for a boutique hotel?             |
| t04 | en   | test-seed-golden |    12 | can you create a smart home controller app for lights and thermostats?  |
| t05 | en   | test-seed-golden |     9 | build me a clinic appointment and medical record system                 |
| t06 | en   | test-seed-golden |     7 | make a diagram for a ride-hailing app                                   |
| t07 | en   | test-seed-golden |    11 | build a management system for a fitness center with group classes       |
| t08 | en   | test-seed-golden |     9 | can you design a self-service city bike rental system?                  |
| t09 | en   | unseen-domain    |    11 | could you create a shop-floor system for tracking assembly work orders? |
| t10 | en   | seen-domain      |    10 | package delivery and shipment tracking app for senders and couriers     |
| t11 | vi   | seen-domain      |    11 | tôi đang cần hệ thống quản lý giao hàng trực tuyến                      |
| t12 | en   | seen-domain      |    10 | can you build a digital banking platform for personal accounts?         |
| t13 | vi   | unseen-domain    |    13 | bên bạn có làm được trang nộp hồ sơ dịch vụ công không?                 |
| t14 | en   | unseen-domain    |     8 | make a reservation system for municipal community facilities            |
| t15 | vi   | seen-domain      |    11 | tôi muốn có phần mềm quản lý đặt tour du lịch                           |
| t16 | vi   | seen-domain      |    11 | Tôi cần một hệ thống theo dõi thiết bị công nghiệp.                     |
| t17 | en   | seen-domain      |     8 | Could you make an e-commerce product return system?                     |
| t18 | en   | seen-domain      |     9 | Design a sensor deployment monitoring system for industrial IoT.        |
| t19 | vi   | unseen-domain    |    12 | tôi cần phần mềm quản lý sản xuất và bảo trì máy                        |
| t20 | en   | seen-domain      |    10 | Can you create a flight and hotel travel booking platform?              |
| t21 | en   | unseen-domain    |     9 | Could you sketch a factory batch production tracking system?            |
| t22 | en   | seen-domain      |    10 | I need a system for an online multiplayer gaming platform.              |
| t23 | en   | unseen-domain    |    10 | Make me a diagram for a community facility booking system.              |
| t24 | en   | seen-domain      |    10 | can you design an online store where vendors sell products?             |
| t25 | en   | seen-domain      |     8 | retail banking app for customer accounts and transfers                  |
| t26 | en   | seen-domain      |     8 | I need a hiring and employee management system                          |
| t27 | vi   | seen-domain      |    11 | vẽ cho mình sơ đồ hệ thống quản lý nhân sự                              |
| t28 | en   | unseen-domain    |     8 | can you make a road repair request system?                              |
| t29 | en   | seen-domain      |     9 | I need a management system for a medical clinic                         |
| t30 | en   | unseen-domain    |     9 | smart factory system for work orders and quality checks                 |
| t31 | en   | unseen-domain    |    10 | can you create a machine fault and repair tracking system?              |
| t32 | vi   | unseen-domain    |    11 | bạn tạo giùm mình hệ thống cấp giấy hộ tịch nhé?                        |
| t33 | en   | seen-domain      |    10 | could you design a real estate listing and viewing system?              |
| t34 | vi   | unseen-domain    |    12 | em muốn có phần mềm quản lý sửa máy móc trong xưởng.                    |
| t35 | vi   | seen-domain      |    10 | vẽ giúp mình sơ đồ trang đăng ký khóa học.                              |
| t36 | vi   | unseen-domain    |    13 | có thể làm giúp bên mình hệ thống một cửa điện tử không?                |
| t37 | en   | unseen-domain    |    10 | I need a factory production order and quality check system              |
| t38 | vi   | unseen-domain    |    13 | tôi muốn có phần mềm quản lý cấp phát vật tư nhà máy.                   |
| t39 | vi   | unseen-domain    |     9 | phần mềm theo dõi sản xuất tại phân xưởng                               |
| t40 | en   | unseen-domain    |     8 | municipal portal for property permits and environmental complaints      |
| t41 | en   | unseen-domain    |    10 | I need a production tracking system for factory floor assembly          |
| t42 | en   | unseen-domain    |    10 | can you make a public housing application and placement system?         |
| t43 | vi   | unseen-domain    |    11 | tôi cần một hệ thống cấp và đổi thẻ căn cước                            |
| t44 | en   | unseen-domain    |    10 | Can you build a system to manage industrial machine tools?              |

## 4. Arms

| Arm          | What is sent to the fine-tuned diagram model                                                        |
| ------------ | --------------------------------------------------------------------------------------------------- |
| `direct`     | the short request as it is (what the panel does with "Sinh thẳng, không viết lại")                  |
| `writer-1.1` | the draft of `POST /api/ai/requirements/draft` without answers, `writer-1.1` + self-check, as it is |
| `writer-ft`  | the draft of the same endpoint without answers, `writer-ft-1.0`, as it is                           |

- **Writer failure.** When the writer gives no usable draft (an `error` event), the short request is sent instead
  (`promptSource = short-fallback`) and the run counts in its arm as it is.
- **Infrastructure failure.** A run whose job fails with `model-error`, `model-timeout`, `collab-unavailable` or
  `interrupted`, or whose writer call fails with `model-error`, `model-timeout`, `internal`, a dropped stream, a
  network error or HTTP 5xx, is repeated once after 30 s in a new project (`infraRetries = 1`); the repeat counts,
  whatever its result.
- **Order, settings and cache.** All 44 inputs of `direct`, then of `writer-1.1`, then of `writer-ft`. Before each arm
  the AI service is recreated with the arm's settings (a temporary compose override; `direct` with the compose
  defaults) and LiteLLM's response cache is purged (Redis keys `litellm.cache:*` and the in-memory cache, by
  recreating the container). Any model call answered from the cache is reported (`cacheHits`) and makes the run exit
  with code 2. At the end the AI service is recreated with its defaults.
- **Checks during the run.** Every draft must report the arm's prompt version (`done.promptVersion`) and every writer
  call the arm's alias (`requestedModel` of the usage event: `uml-writer` for `draft`/`draft_check` of `writer-1.1`,
  `uml-writer-ft` for `draft` of `writer-ft`); otherwise the run stops.
- One account for the run (its daily token limit raised for the run), one new project per input and arm.

## 5. Metrics

Per run (one input in one arm), read from the platform — the job and its steps (`GET /api/ai/jobs/{id}`), the
`usage.recorded` events, the job's change set and its final IR (`ai.jobs.final_ir`):

| Metric                                          | Definition                                                                                                                                                                                                                                       |
| ----------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `useCasesF1` (**primary**)                      | F1 of the use case names of the written use case diagram against the gold diagram of the input's source — `uml_eval.metrics.score_ir` (normalised names, greedy fuzzy match ≥ 0.85, no semantic matcher), run by `py -m uml_eval.writer_ft_eval` |
| `actorsF1`, `ucRelationsF1`                     | the same scorer: actor names; use case relations typed `(from, to, type)` through matched names                                                                                                                                                  |
| `classesF1`, `attributesF1`, `classRelationsF1` | the same scorer on the class diagram against the gold class diagram (every test source has one): class names, attribute names on matched classes, typed class relations                                                                          |
| `succeeded`                                     | the job ended `succeeded`: both diagrams written. A job that wrote nothing scores 0 on every F1 (the gold diagrams are never empty)                                                                                                              |
| `schemaValidFirst`, `lintCleanNoRepair`         | as W14.4: for both diagrams, the first answer passed the schema / was accepted as it was                                                                                                                                                         |
| `repairRounds`                                  | repair rounds of the two diagrams added                                                                                                                                                                                                          |
| `nearDuplicatePairs`                            | W15.1 rule (a) (`e2e/eval/writer-dev/lib.ts`): pairs of use case names of the final IR with the same object after removing generic verbs, filler words and a plural -s                                                                           |
| writer                                          | wall time of the draft, the self-check included (script clock); writer calls; their model latency and tokens in/out (usage events, steps `draft`, `draft_check`)                                                                                 |
| `jobTotalMs`, `timeToDiagramMs`                 | job `finishedAt − createdAt`; writer wall time + `jobTotalMs`                                                                                                                                                                                    |

No new metric code: the F1 values are those `score_ir` returns for every other table of this project.

## 6. Comparisons and decisions

Fixed now. Two pairs, both read as "does `writer-ft` do better than …": **`writer-1.1 → writer-ft`** (main question)
and **`direct → writer-ft`**. Per input the two runs are paired; a win is an input where `writer-ft`'s value is better
(higher F1 or `succeeded`), ties are dropped, and an exact two-sided sign test is run on wins vs losses.

- **Primary metric `useCasesF1`.** The wording is: **"writer-ft better"** when p < 0.05 and wins > losses; **"writer-1.1
  better"** / **"direct better"** when p < 0.05 and losses > wins; **"no evidence of a difference"** otherwise — never
  "no difference" or "equivalent".
- **Secondary, same wording, reported but never overriding the primary:** `classesF1`, `succeeded`.
- Everything else (actor and relation F1, attribute F1, lint, repair rounds, near-duplicates, writer time and tokens,
  time to diagram) is reported per arm and paired (wins/ties/losses, median difference) as description only.
- With n discordant inputs a verdict needs, for example, 6 of 6 (p = 0.031), 9 of 10 (p = 0.021), 10 of 12
  (p = 0.039), 15 of 20 (p = 0.041), 21 of 30 (p = 0.043), 29 of 44 (p = 0.049). Two pairs are tested at α = 0.05 each,
  without correction; each is reported with its p-value.
- **Default writer of the demo — recommendation rule, fixed now (the owner decides):** `writer-ft` becomes the default
  (`AI_WRITER_PROMPT=writer-ft-1.0`) when, on `writer-1.1 → writer-ft`, neither the primary metric nor `succeeded` says
  "writer-1.1 better" and `writer-ft`'s median writer time is not higher than `writer-1.1`'s (it needs one call to a 4B
  model instead of two to an 8B one). Otherwise `writer-1.1` stays the default. `direct → writer-ft` informs the thesis,
  not the default: the writer layer stays in the product because the user reads and edits the draft.

## 7. Outputs

`run.ts` writes the numbers under `Web/docs/measurements/`: `<day>-writer-ft-<label>-jobs.csv` (one row per run,
every metric of §5 except the F1 values) and `-calls.csv` (every model call: step, attempt, outcome, model, cache
hit, fallback, tokens, latency). The texts — drafts, final IR, the PlantUML of every generated diagram — go to
`ml/eval/runs/writer-ft/<day>-<label>/` (git-ignored: model outputs on test-split inputs stay off GitHub, owner
decision of 2026-10-20). `py -m uml_eval.writer_ft_eval score` writes `-scores.csv` (the F1 values per run, with the
gold's SHA-256); `summarize.ts` writes `-summary.csv` (every number of the tables, one per row) and `-summary.md`.
Every number reported in the README or the thesis is copied from the summary and traces back to rows of the jobs and
scores CSVs.

## 8. Limits, stated in advance

- **Short inputs carry less than the gold text.** A gold diagram holds the actors, functions, rules and data of a
  requirements text of 126–414 words; 7–13 words cannot state most of them, so every arm misses most gold use cases
  and classes and the absolute F1 values are low by construction. They are not a quality score of any arm: only the
  paired comparison is read.
- One seed, one run per input and arm; 44 inputs (31 English, 13 Vietnamese): numbers per language or slice are
  description only.
- The inputs come from the same teacher procedure as the fine-tuned writer's training inputs: they are in its training
  distribution by design (that is what the training is for), not in `writer-1.1`'s. The teacher's model family also
  helped synthesise the dataset's texts; the test split was reviewed by a person (2026-10-09).
- Name matching is lexical: a use case named differently with the same meaning is a miss for every arm alike.
- The two writer arms are compared as the product would serve them — `writer-1.1` with two calls to an 8B model,
  `writer-ft` with one call to a 4B model — not as equal budgets.
- Drafts are accepted unchanged, without a user reading or editing them.
- Times are those of a Kaggle T4 through a tunnel, one worker, one run at a time; both writers sit on the same T4.

## 9. Results

Run of 2026-12-05: Kaggle T4 x2 (served from the notebook's interactive session), Ollama 0.40.21, `uml-qwen3-8b:v1.1`, `qwen3:8b`, `uml-writer-qwen3-4b:v1` (GGUF sha256 `4dea01128043ef5f287c484514cd77414500e06f03bcbba2fa645a48fe3f492d`, the adapter of epoch 1), cloudflared 2026.12.0; 132 runs from 11:09 to 14:53 (UTC+7), 422 model calls, no cache hit, no fallback, no infrastructure retry. Full tables: [`2026-12-05-writer-ft-uml-qwen3-8b-v1.1-summary.md`](2026-12-05-writer-ft-uml-qwen3-8b-v1.1-summary.md); every number below is copied from it.

| Metric (per arm, 44 inputs)               | direct | writer-1.1 | writer-ft |
| ----------------------------------------- | -----: | ---------: | --------: |
| Jobs succeeded                            |     37 |         42 |        40 |
| Schema-valid first answer (both diagrams) |     34 |         40 |        41 |
| Lint-clean without repair (both diagrams) |     29 |         37 |        40 |
| Repair rounds, total                      |     10 |          6 |         3 |
| **Use case F1 (primary)**, mean           |  0.118 |      0.109 |     0.187 |
| Use case F1, median                       |  0.043 |      0.106 |     0.148 |
| Use case F1, micro                        |  0.119 |      0.124 |     0.195 |
| Actor F1, mean                            |  0.299 |      0.281 |     0.287 |
| Class F1, mean                            |  0.213 |      0.237 |     0.228 |
| Attribute F1, mean                        |  0.120 |      0.123 |     0.150 |
| Near-duplicate use case pairs, total      |      6 |         11 |         5 |
| Writer time, median s (self-check incl.)  |      – |       17.8 |       4.8 |
| Writer calls per draft, median            |      – |          2 |         1 |
| Writer tokens out, median                 |      – |        557 |       269 |
| Time to diagram, median s                 |   57.8 |       80.3 |      52.9 |

| Pair                   | Metric          | Wins | Ties | Losses |     p | Verdict (protocol §6)       |
| ---------------------- | --------------- | ---: | ---: | -----: | ----: | --------------------------- |
| writer-1.1 → writer-ft | **use case F1** |   22 |   12 |     10 | 0.050 | no evidence of a difference |
| writer-1.1 → writer-ft | class F1        |   17 |   12 |     15 | 0.860 | no evidence of a difference |
| writer-1.1 → writer-ft | succeeded       |    2 |   38 |      4 | 0.688 | no evidence of a difference |
| direct → writer-ft     | **use case F1** |   20 |   11 |     13 | 0.296 | no evidence of a difference |
| direct → writer-ft     | class F1        |   19 |    6 |     19 | 1.000 | no evidence of a difference |
| direct → writer-ft     | succeeded       |    6 |   35 |      3 | 0.508 | no evidence of a difference |

- **Main question: no verdict.** writer-ft won 22 inputs and lost 10 on use case F1; the exact two-sided p is
  0.0501, just above the 0.05 fixed in advance (23 wins would have given 0.035). The wording stays "no evidence of a
  difference"; the direction favours writer-ft, and it is not reinterpreted.
- Description only: writer-ft writes its draft in 4.8 s instead of 17.8 s (one 4B call instead of two 8B calls), with
  about half the output tokens; its diagrams have fewer near-duplicate use cases (5 pairs vs 11) and the highest mean
  use case F1 in English, Vietnamese, seen and unseen domains — but not on the 8 golden sources (0.150 vs 0.177 for
  writer-1.1 and 0.218 direct). Against `direct` there is no difference in F1; writer-ft gives more first answers that
  are lint-clean (14 inputs vs 3) and fewer repair rounds.
- **Demo default (protocol §6 rule):** neither the primary metric nor `succeeded` says "writer-1.1 better" and
  writer-ft's median writer time is lower, so the rule recommends writer-ft; the owner decides. Owner's decision (2026-12-05): writer-ft is the default. Not measured here: a
  draft written with the user's answers to the clarifying questions (no clarify arm), which the product uses.
- Deviations, none of them touching inputs, arms, metrics or decisions: the models were served from the notebook's
  interactive session (its committed version stayed queued); the tunnel cell of the notebook was changed after the
  protocol was fixed (retries, cloudflared's message printed); the run was paused once from 12:16 to 12:31 for a
  manual test of the panel and resumed with the same command (AI service recreated with the arm's settings, cache
  purged, the input in progress — `direct` t33 — run again in a new project).

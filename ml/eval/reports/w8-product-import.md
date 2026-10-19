# Product job export: import and failure classification (W8, part 1)

Input for the edit/repair metrics and the v3 decision of the next step. Counts only; prompts and diagrams stay in the
local import (`ml/eval/product/`, not in git).

## Import

| Item | Value |
|---|---|
| Export | `export_jobs.py --since 2026-01-01`, 142 jobs (exporter's own count), run 2026-10-19 on the local stack |
| Export SHA-256 | `af65004303e17e5d…` |
| Import id | `0b474298f583f7f2` (rules v1, gold = 11 golden samples + `uml-v1.1.0`) |
| Lines | 142 = 0 blank + 0 quarantined + 142 processed |
| PII | every line `scrubbed: true`, `storedRaw: false`; 0 masks applied; no residual e-mail/URL/phone |
| Idempotency | second run: `unchanged`, files byte-identical, read-only |

Every axis below adds up to 142 (the importer refuses to write otherwise).

## Who answered

| Origin | Jobs | Evidence |
|---|---:|---|
| model (fine-tuned Qwen3-8B v1 through LiteLLM/Ollama) | 32 | none of the markers below |
| mock (end-to-end mock LLM) | 107 | `[mock:…]` marker, mock element names, or output identical to `sample_011` |
| test-double | 2 | model `fake/…` |
| stub | 1 | model `stub` |

Only the 32 real-model jobs say anything about the model; the rest exercise the platform and are reported separately.
All 32 come from the latency run of 2026-10-19 (11 golden requirement texts, then one fixed edit instruction).

## Real-model jobs (32)

| Category | Generate (18) | Edit (14) |
|---|---:|---:|
| ok | 14 | 7 |
| changeset-mismatch | 0 | 7 |
| lint (`orphan-usecase`) | 3 | 0 |
| model-error | 1 | 0 |
| schema, semantic, timeout, fallback, platform, cancelled, unknown | 0 | 0 |

| Phase | Jobs | | CRUD applied | Jobs |
|---|---:|---|---|---:|
| generate (first answer) | 12 | | create | 20 |
| repair | 6 | | mixed | 7 |
| edit | 14 | | update | 1 |
| | | | none (failed) | 4 |

- **Edits are the main real failure: 7 of 14.** Asked to add an actor, the model also removed something nobody asked to
  remove in 6 jobs (an actor and its association, or a generalization); in 1 job it only reworded a constraint and added
  nothing. The service applied these because they are valid diagrams; the change set shows the loss.
- **Repair:** 6 generate jobs entered repair. 3 recovered (`orphan-usecase`, `unknown-type`, `enum-relation`, one each);
  3 failed on `orphan-usecase` after both rounds, with the same lint codes every round (the answers differed: the
  service's repeated-answer stop did not fire) (use case diagram, 2 different requirement texts).
  `orphan-usecase` is 16 of the 18 lint findings over all attempts.
- **Output format:** 1 class answer was broken JSON and succeeded on the retry; no prose answers from the real model.
- **model-error:** 1 class call answered HTTP 500 after 173 s.
- **Fallback: 0** — no job was answered by the fallback model, so every number above is the fine-tuned model's.
- **Gold:** all 18 generate jobs match a golden sample by prompt hash, but they predate the stored final IR, so no
  semantic score exists for them; edit instructions came from the latency script, not from the dataset (no match).

## Limits

- 32 real-model jobs, one edit instruction repeated 14 times: enough to name failure kinds, not to estimate rates.
- 106 of 142 jobs were exported before the final IR was stored: semantic scores and the change-set-vs-IR check run only
  on later jobs. A new export after real use fills this.
- An edit is never scored against gold: the product edits the user's diagram, not the record's current diagram. Its
  checks are the change set against the instruction (gold op when the instruction is a dataset one, else its verbs) and
  against the written IR.
- Mock detection and the requested-operation verbs are heuristics; both are visible per job (`originEvidence`,
  `requestedCrud`) and versioned with the rules.

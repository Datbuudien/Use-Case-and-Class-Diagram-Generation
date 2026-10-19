# Is a v3 model needed? Gate and decision (W8, part 2)

**Decision: v3 required.** Lint pass before repair is 34/46 = 73.9 % (gate: v3 below 85 %). The whole 95 % interval
(59.7–84.4 %) is under the threshold. Fallback rate is 0/32 (gate: v3 above 10 %).

The machine-readable record is `reports/w8-v3-decision.json`. It is regenerated from the frozen product import
`0b474298f583f7f2` (W8 part 1, `reports/w8-product-import.md`), and the next step reads its `gate.outcome` and
`failureFamilies`.

```
py -m uml_eval product-import --export product/exports/jobs-2026-10-19.jsonl --expect-jobs 142   # -> unchanged
py -m uml_eval decide-v3 --import product/imports/0b474298f583f7f2 --out reports/w8-v3-decision.json --check  # -> matches
```

## What is counted

- **Jobs:** the 32 real-model jobs only. The 107 mock, 2 test-double and 1 stub jobs are excluded.
- **Steps:** a step is one diagram the model was asked for. There are 46 answered steps: 18 use case, 14 class and 14
  edit. One class step got no answer (HTTP 500) and is not in the lint rates. The 3 jobs whose use case step failed
  never reached their class step.
- **Before and after repair:** before repair is a step's first answer, after repair is its last.
- **Lint pass:** the frozen W3 `lintClean` (`release.score_record`). The answer as the model wrote it must be one JSON
  object, valid against the schema and clean under uml_schema lint.
- **Fixes:** the service lints *after* its deterministic fixes. A fix fires only on a fault, so each recorded fix is
  mapped back to the fault it repaired: `cascade:relation` means `missing-endpoint`, `enum-dependency:*` means
  `enum-dependency`. A fix with no mapping stops the decision.
- **Fallback rate:** jobs with a call answered by the fallback model, divided by the 32 jobs.
- **Gate comparison:** rates are compared as exact fractions, so the outcome depends on the import alone.

## Gate

| Condition | Count | Rate | 95 % CI | Triggers |
|---|---:|---:|---|---|
| Fallback rate (> 10 %) | 0 / 32 jobs | 0.0 % | 0.0–10.7 % | no |
| Lint pass before repair (< 85 %) | 34 / 46 steps | 73.9 % | 59.7–84.4 % | **yes** |

The fallback number is robust. 0 of 56 answered calls came from the fallback, and every answer came from `uml-ollama`.
Counting the one failed call as a fallback gives 1/32 = 3.1 %, still under 10 %.

**The lint result depends on which reading is used.** The service's own record (after its fixes) gives:

| Reading | Before repair | Gate |
|---|---:|---|
| W3 `lintClean` (raw answer), **the gate metric** | 34/46 = 73.9 % | v3 |
| Service record, after fixes | 39/46 = 84.8 % | v3 |
| Service record, after fixes, rejected outputs left out | 39/45 = 86.7 % | skip |

The fixes hide 5 faults:
- **4 edit answers** kept a relation to an actor they had deleted (`missing-endpoint`).
- **1 class answer** had an unbacked enum dependency.

The third reading clears 85 % only by leaving out the one rejected answer, and only by 1.7 points.

## Lint pass per step (W3 reading; the service record after fixes is in brackets)

| Step | Before repair | After repair |
|---|---:|---:|
| use case | 14/18 = 77.8 % (14/18) | 15/18 = 83.3 % (15/18) |
| class | 10/14 = 71.4 % (11/14) | 12/14 = 85.7 % (14/14) |
| edit | 10/14 = 71.4 % (14/14) | 10/14 = 71.4 % (14/14) |
| all | 34/46 = 73.9 % (39/46) | 37/46 = 80.4 % (43/46) |

**Repair.** 6/46 steps entered repair and 3 of them recovered (1 round each). The other 3 used both rounds and failed
with the same `orphan-usecase` codes in every round.

**Output format.** 1/46 first answers was broken JSON. The format retry recovered it.

**Comparison with the offline run.** The 18 generation prompts are golden texts. Their raw lint pass, 24/32 = 75 %,
equals ft-v1's golden test_seed slice (12/16 = 75 %), but the failures sit elsewhere:
- **Offline:** use case 8/8, class 4/8.
- **Product:** use case 14/18 (`orphan-usecase`), class 10/14.

## Edits (14 jobs, one instruction: add an actor; no gold — the product edits the user's diagram)

| Check | Jobs |
|---|---:|
| Requested operation applied | 13/14 |
| Removed something nobody asked to remove | **6/14** |
| Raw answer kept a dangling relation (service cascaded it) | 4/14 |
| Clean (`ok`) | 7/14 |

The gate does not measure edit quality. Even so, this family has the highest share of all failures.

## Generation against gold

None of the 18 real-model generation jobs can be scored. All 18 match a golden sample, but all 18 predate the stored
final IR (n = 0). The W3 generation metrics (`score_ir`, release wrapping) run as soon as an export holds such jobs.

## Failure families and actions (priority = share, then occurrences)

The `uml-v1.1.0` train coverage column was measured on 2026-10-19 from `train.jsonl`/`records.jsonl` (1,339
records).

| Family | Share | Gate | Action | Train coverage |
|---|---:|---|---|---|
| `edit:unrequested-delete` | 6/14 edits | — | data: `edit` create node/relation (use case), add-only, gold keeps everything | create/node/usecase: 15 records |
| `edit:missing-endpoint` | 4/14 edits | lint | the same add-only data, plus delete records whose gold cascades | (same root cause as above) |
| `usecase:orphan-usecase` | 4/18 use case | lint | data: use case generation where every use case is linked; semantic repair records that add the association | repair orphan-usecase: 26 (all structural) |
| `class:enum-relation` | 1/14 class | lint | data: enums reached only by dependency; structural repair records | repair enum-relation: 0 |
| `class:unknown-type` | 1/14 class | lint | data: declared types only; structural repair records | repair unknown-type: 10 |
| `class:enum-dependency` | 1/14 class | lint | none: the service fix restores the edge losslessly | 406/406 class records have an enum |
| `edit:op-mismatch` | 1/14 edits | — | the add-only edit data | — |
| `output:rejected` | 1/14 class | lint | runtime: output length/truncation; the retry already recovers it | — |
| `call:model-error` | 1/32 jobs | — | runtime: Ollama HTTP 500 after 173 s; check memory/timeout and the fallback key | — |

## Limits

- **Small sample.** The gate rests on 46 steps from 32 jobs: 11 requirement texts and a single edit instruction
  repeated 14 times. The interval is wide, but it lies wholly below 85 %.
- **Fixes are read back, not re-linted.** The export keeps no raw answers. The fault behind each fix comes from the
  fix's own trigger condition (`services/ai app/pipeline/autofix.py`), so the lint code is implied rather than re-run.
- **Threshold and reading.** The 85 % threshold comes from the W8 plan. The choice of the W3 reading follows the
  instruction to use the frozen W3 metrics; the other two readings are reported above, not hidden.

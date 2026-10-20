# Targeted data v3: `uml-v1.2.0` (W8, part 3)

**Action follows the gate.** The W8 decision record (`ml/eval/reports/w8-v3-decision.json`, SHA-256 `9e53394e…`) says
`v3-required`: lint pass before repair was 34/46 = 73.9 %, below 85 %. So targeted data was generated. Every step loads
the focus `w8-v3-product-failures` (`config/focus.yaml`), which refuses any other gate outcome and pins that hash.

`uml-v1.2.0` = `uml-v1.1.0` + 314 targeted records. The test split is unchanged.

## Verification (`pipeline verify-targeted`, result `ok`, no problems)

- **`test.jsonl`:** byte-identical to `uml-v1.1.0` (SHA-256 `25f3aa59a039ead1…`, 151 records). Rebuilding a release
  from the untouched `uml-v1.1-candidate` reproduces all four `uml-v1.1.0` files byte for byte.
- **Additive:** all 1,639 base records are present unchanged (split, task, prompt hash, target hash). Every other
  record is a targeted one.
- **Splits:** targeted records are in train/validation only. None shares a prompt or target with a test record.
- **No leakage:** the highest Jaccard (5-shingles) between a targeted source's requirements and any test source or golden
  test_seed is 0.082, against a threshold of 0.5.
- **Lint:** every targeted target is lint-clean. Every targeted repair's `errors` equal the lint of its input.
- **Release files:** hashes in `manifest.json` verify (`pipeline verify-release`).

| Split | uml-v1.1.0 | uml-v1.2.0 | Added |
|---|---:|---:|---:|
| train | 1,339 | 1,625 | 286 |
| validation | 149 | 177 | 28 |
| test | 151 | 151 | 0 |

## What was added, per failure family

| Decision family | Slice | Train before | Added (train + val) |
|---|---|---:|---:|
| `edit:unrequested-delete`, `edit:op-mismatch` | add an actor (with the use cases only it reaches); the rest of the diagram stays unchanged | 0 actor adds | 34 + 5 |
| | add a use case (with the use cases only it reaches) | 15 use case adds | 22 + 3 |
| | add one relation | 5 | 18 + 2 |
| `edit:missing-endpoint` | delete an actor/use case together with its relations, constraints and orphaned use cases | 16 | 27 + 3 |
| `usecase:orphan-usecase` (generation) | focused sources, below | — | 45 + 5 |
| `usecase:orphan-usecase` (repair) | 1-2 orphans; the target restores the link, never deletes the use case | 26 | 37 + 3 |
| `class:enum-relation` (generation + repair) | focused sources; enum dependency turned into an association, or an association added next to it | 0 repairs | 28 + 2 |
| `class:unknown-type` (generation + repair) | focused sources; external system used as a parameter type (17), undeclared attribute type (13) | 10 | 30 + 0 |

The decision also lists `class:enum-dependency`, `output:rejected` and `call:model-error`. All three are runtime
actions, so no data was added for them.

**Orphan repair variants (40).** 24 plain associations; the other 16 cut an extend, an include, a secondary-actor
association or several associations. The repair slices draw first from sources that contain the product situation.
Without that preference a random pick gave only 2 include/extend cases.

## Focused sources (50, ids `sample_150`..`sample_199`)

- **Generation:** Antigravity worker (`agy`, Gemini 3.8 Flash, high effort) with the existing lessons and approved
  examples, plus the focus text in the job. Single judge: Claude, `--only-judge claude`. Run `w8_v3_targeted`, plan
  indices 490..539.
- **Outcome:** 50/50 accepted. 63 Claude reviews; 22 % first failed the lint/PlantUML gate, 26 % needed a fix round.
- **Admission:** all 50 joined, 45 train and 5 validation (seeded, stratified). None was near-golden (> 0.8),
  a duplicate (≥ 0.9) or a test leak (≥ 0.5).
- **Focus coverage:**
  - external system as secondary actor only: 50/50, modelled as a class: 0;
  - actor generalization: 49/50 (the uml-v1.1 train set has 3 of 406);
  - use case reached only through include/extend: 46/50;
  - enum linked by anything but a dependency: 0.
- **Languages:** 30 en, 20 vi.
- **Multiplicity sweep (Claude, new sources only):** 15 fixes kept on 12 sources, 1 rejected by the code check
  (`curation/train-multiplicity-v3-targeted.json`).

## Derived records

- **Built:** 215 (115 edits, 100 repairs), 0 exact duplicates of existing records. 97 of them come from the focused
  sources.
- **Edit instructions:** written by the worker and checked by code (every changed element named, no ids). 83 passed on
  the first attempt and 12 on the retry.
- **Deletion fix:** the 20 remaining failures were all deletions. The builder had required a deletion to also name the
  elements its links pointed to. Deletions now name only what is removed, as in the v1 derivation. A fresh re-derivation
  with the fix equals the stored records, and the 20 were then phrased successfully.
- **Claude light review:** 114/115 ok. The one flagged edit is left out of the release (`excludedDerived.edit:review`).
- **Repairs:** all structural (`errors` = lint output), so they need no semantic review.

## Reproduce

The commands are in the README section "Targeted data v3 (W8)". Seeds: assemble `uml-v1.2`, derive
`uml-v1.2-targeted`.

## Limits

- **Single judge.** The targeted sources were judged by one judge (Claude); the base sources had two. The manifest
  records this in `sources.judging`.
- **Validation is small.** unknown-type repairs have none, by seeded chance.
- **Untested effect.** Whether the data lifts the product lint rate is measured in part 4. Use the unchanged test set
  plus the product failure slices.

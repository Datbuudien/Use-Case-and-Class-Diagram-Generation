# Fine-tuned v1 — evaluation on the uml-v1.1.0 test split

| Item | Value |
|---|---|
| Test set | `uml-v1.1.0` test split: 151 records = usecase 44, class 44, edit 41, repair 22 (structural 13, semantic 9); 36 sources reviewed by the owner + 8 golden test_seed samples; 40 generation records from 20 sources in 2 domains never seen in training (manufacturing, public_services) |
| Models | `base-0shot`: Qwen3-8B (Unsloth 4-bit) with the exact stored prompt · `base-2shot`: same + 2 demonstrations (the 2 shortest train records of the same task) · `finetuned-v1`: same base + LoRA `lora-uml-v1.1` (`ml/finetune/runs/v1/RUN.md`) |
| Decoding | greedy, thinking disabled, max 6144 new tokens, no repair loop (single attempt) |
| Hardware | Kaggle, 2 × T4, notebook `ml/finetune/kaggle_eval_uml_v1_1.ipynb`, 8.83 h for the three runs |
| Scoring | `py -m uml_eval score-release` (`ml/eval/uml_eval/release.py`): names matched after normalisation with fuzzy ratio ≥ 0.85, no semantic matcher; edit/repair compared as id-free facts |
| Raw runs | `ml/eval/runs/v1/preds-*.jsonl`, reports `report-*.json`, tables `compare.md` |

Reproduce:
```
py -m uml_eval score-release --release ../data-pipeline/datasets/uml-v1.1.0 --pred runs/v1/preds-finetuned.jsonl --out runs/v1/report-finetuned.json
py -m uml_eval compare base-0shot=runs/v1/report-base-0shot.json base-2shot=runs/v1/report-base-2shot.json finetuned-v1=runs/v1/report-finetuned.json
```

## Summary

- **Format contract.** Fine-tuned v1 returns one schema-valid IR object in 150/151 records (99.3%) and a lint-clean diagram
  in 92.1% without any repair round. The base model writes JSON (97.4%) but only 36.4% is schema-valid: it invents its own
  ids (`actor1` instead of `a1`) and, for Vietnamese requirements, Vietnamese element names, which the modelling policy
  forbids. Two demonstrations fix the ids (schema 81.5%) but make the model wrap its answer in prose or code fences in
  26.5% of the records.
- **Content.** Fine-tuning improves every task. Largest gains: class relations F1 19.6 → 60.8, methods 11.8 → 59.6,
  typed attributes 4.5 → 65.1, enums 2.0 → 87.2 (base-0shot → v1); repair fix F1 42.5 → 78.3 with 100% lint-clean output;
  edit change F1 86.5 → 95.3 with 99.7% of untouched content preserved.
- **Generalisation.** On the 2 unseen domains (20 sources) v1 scores as high as on seen domains (class F1 85.5 vs 81.6, class
  relation F1 71.2 vs 58.9), so the model did not memorise the training domains.
- **Weak spots.** (1) the 8 human-written golden samples: fewer methods than the gold (method F1 26.8) and lint-clean
  only 75%; (2) Vietnamese use-case naming (use case F1 43.4 vs 67.8 in English, see analysis); (3) semantic repair
  fix F1 61.5 on only 9 records.

## Tables

### Output format (% of records)

**overall**

| Model | n | JSON | Schema | Lint | Exact | Extra text |
|---|---|---|---|---|---|---|
| base-0shot | 151 | 97.4 | 36.4 | 31.8 | 16.6 | 0.0 |
| base-2shot | 151 | 59.6 | 81.5 | 57.6 | 15.9 | 26.5 |
| finetuned-v1 | 151 | 99.3 | 99.3 | 92.1 | 27.8 | 0.0 |

**task=usecase**

| Model | n | JSON | Schema | Lint | Exact | Extra text |
|---|---|---|---|---|---|---|
| base-0shot | 44 | 97.7 | 0.0 | 0.0 | 0.0 | 0.0 |
| base-2shot | 44 | 72.7 | 100.0 | 84.1 | 0.0 | 27.3 |
| finetuned-v1 | 44 | 100.0 | 100.0 | 97.7 | 0.0 | 0.0 |

**task=class**

| Model | n | JSON | Schema | Lint | Exact | Extra text |
|---|---|---|---|---|---|---|
| base-0shot | 44 | 100.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| base-2shot | 44 | 36.4 | 65.9 | 9.1 | 0.0 | 31.8 |
| finetuned-v1 | 44 | 100.0 | 100.0 | 81.8 | 0.0 | 0.0 |

**task=edit**

| Model | n | JSON | Schema | Lint | Exact | Extra text |
|---|---|---|---|---|---|---|
| base-0shot | 41 | 97.6 | 97.6 | 90.2 | 48.8 | 0.0 |
| base-2shot | 41 | 65.9 | 80.5 | 70.7 | 51.2 | 24.4 |
| finetuned-v1 | 41 | 97.6 | 97.6 | 92.7 | 65.9 | 0.0 |

**task=repair**

| Model | n | JSON | Schema | Lint | Exact | Extra text |
|---|---|---|---|---|---|---|
| base-0shot | 22 | 90.9 | 68.2 | 50.0 | 22.7 | 0.0 |
| base-2shot | 22 | 68.2 | 77.3 | 77.3 | 13.6 | 18.2 |
| finetuned-v1 | 22 | 100.0 | 100.0 | 100.0 | 68.2 | 0.0 |

### Content quality per task (F1 %, micro)

**task=usecase**

| Model | Actor F1 | Use case F1 | Relation F1 |
|---|---|---|---|
| base-0shot | 65.1 | 46.4 | 39.3 |
| base-2shot | 82.7 | 56.1 | 47.8 |
| finetuned-v1 | 88.0 | 61.5 | 54.6 |

**task=class**

| Model | Class F1 | Enum F1 | Attr F1 (name+type) | Method F1 | Relation F1 |
|---|---|---|---|---|---|
| base-0shot | 77.0 | 2.0 | 4.5 | 11.8 | 19.6 |
| base-2shot | 61.3 | 71.4 | 42.6 | 14.1 | 18.4 |
| finetuned-v1 | 81.0 | 87.2 | 65.1 | 59.6 | 60.8 |

**task=edit**

| Model | Change F1 | Untouched kept |
|---|---|---|
| base-0shot | 86.5 | 99.4 |
| base-2shot | 80.9 | 99.1 |
| finetuned-v1 | 95.3 | 99.7 |

**task=repair**

| Model | Fix F1 | Untouched kept |
|---|---|---|
| base-0shot | 42.5 | 98.0 |
| base-2shot | 30.2 | 96.7 |
| finetuned-v1 | 78.3 | 99.8 |

### Slices (fine-grained F1 %)

| Slice | Model | n | Lint | useCases | classes | attributesTyped | methods | classRelationsTyped | changes |
|---|---|---|---|---|---|---|---|---|---|
| language=en | base-0shot | 108 | 33.3 | 61.2 | 76.9 | 5.0 | 12.1 | 19.2 | 68.2 |
| language=en | base-2shot | 108 | 54.6 | 63.1 | 59.3 | 42.5 | 9.6 | 18.1 | 51.9 |
| language=en | finetuned-v1 | 108 | 91.7 | 67.8 | 81.9 | 68.5 | 57.1 | 61.1 | 90.4 |
| language=vi | base-0shot | 43 | 27.9 | 4.1 | 77.2 | 3.1 | 10.9 | 20.8 | 79.7 |
| language=vi | base-2shot | 43 | 65.1 | 35.4 | 66.7 | 43.0 | 29.0 | 19.3 | 78.5 |
| language=vi | finetuned-v1 | 43 | 93.0 | 43.4 | 78.5 | 55.8 | 68.8 | 59.7 | 89.2 |
| slice=seen-domain | base-0shot | 32 | 0.0 | 44.2 | 76.1 | 5.3 | 10.7 | 12.1 | – |
| slice=seen-domain | base-2shot | 32 | 43.8 | 55.2 | 58.5 | 45.2 | 10.4 | 14.2 | – |
| slice=seen-domain | finetuned-v1 | 32 | 96.9 | 60.6 | 81.6 | 69.8 | 76.4 | 58.9 | – |
| slice=unseen-domain | base-0shot | 40 | 0.0 | 46.7 | 84.1 | 5.4 | 12.0 | 28.2 | – |
| slice=unseen-domain | base-2shot | 40 | 55.0 | 57.0 | 69.0 | 49.1 | 32.9 | 24.4 | – |
| slice=unseen-domain | finetuned-v1 | 40 | 90.0 | 63.8 | 85.5 | 70.1 | 70.1 | 71.2 | – |
| slice=test-seed-golden | base-0shot | 16 | 0.0 | 50.0 | 62.9 | 0.9 | 13.1 | 14.2 | – |
| slice=test-seed-golden | base-2shot | 16 | 31.2 | 55.8 | 50.4 | 20.8 | 0.0 | 13.9 | – |
| slice=test-seed-golden | finetuned-v1 | 16 | 75.0 | 58.3 | 70.9 | 43.9 | 26.8 | 45.5 | – |
| repair:structural | base-0shot | 13 | 46.2 | – | – | – | – | – | 57.1 |
| repair:structural | base-2shot | 13 | 76.9 | – | – | – | – | – | 46.7 |
| repair:structural | finetuned-v1 | 13 | 100.0 | – | – | – | – | – | 86.8 |
| repair:semantic | base-0shot | 9 | 55.6 | – | – | – | – | – | 5.6 |
| repair:semantic | base-2shot | 9 | 77.8 | – | – | – | – | – | 2.8 |
| repair:semantic | finetuned-v1 | 9 | 100.0 | – | – | – | – | – | 61.5 |

### Speed (Kaggle T4, batched, greedy)

| Model | s/record | missing |
|---|---|---|
| base-0shot | 158.7 | 0 |
| base-2shot | 122.7 | 0 |
| finetuned-v1 | 84.1 | 0 |


## Analysis

**Remaining lint errors of v1** (12 of 151 records; 15 errors): `enum-dependency` 6, `orphan-usecase` 2,
`inheritance-kind` 2, `enum-relation` 2, `missing-target` 1, `dup-name` 1, `derived-undefined` 1; one edit answer
was not schema-valid. `enum-dependency` (an enum-typed attribute without the dependency relation) is mechanical: the
product can add the missing dependency deterministically before the repair loop.

**Vietnamese.** Identifiers stay English by policy, so for Vietnamese requirements the model translates. Different
but valid translations ("Officer" vs "RegistrationOfficer", "Issue Identity Card" vs "Issue Citizen Identity Card")
miss the 0.85 fuzzy threshold, so name-based F1 under-states the Vietnamese result. Class-level metrics that depend less
on exact wording are close to English (class F1 78.5 vs 81.9, class relation F1 59.7 vs 61.1).

**Golden samples.** The golden diagrams were written by hand and model more query/derived operations
(`calculateTotal`, `expire`, `isValid`, `availableSeats`); v1 keeps only operations stated as behaviour, which matches
the training data but under-generates against this style.

**Speed.** 84 s per record on a T4 in batches (base-0shot 159 s: it pretty-prints JSON and writes more tokens). Laptop
speed through Ollama is measured separately.

## Decision on a v2 dataset

The demo thresholds of the plan are already met by v1 without a repair loop: JSON valid before repair ≥ 90% (99.3%) and
lint pass ≥ 80% (92.1%). **A v2 dataset is not required to build the product.** Planned next steps:
1. Web W7 uses v1 (`uml-qwen3-8b:v1.1`) with the repair loop and a deterministic `enum-dependency` auto-fix.
2. Optional targeted v2 later, only if time allows: method-rich class samples in the golden style, more Vietnamese
   generation sources, more semantic repair records.
3. Still to run: the GoldenUML class benchmark (comparison with the SoSyM 2026 study) and the repair-loop on/off ablation.

## Limitations

- One greedy run per configuration; no variance estimate.
- Small groups: repair 22 records (semantic 9), golden 16.
- Name matching is lexical (fuzzy ≥ 0.85); synonyms count as misses for every model alike. A manual look at the
  fine-tuned use-case misses shows most are synonyms or granularity choices ("Apply Discount Code" vs "Apply Discount",
  "Accept Ride" vs "Accept Ride Request", "Pay Bill" vs "Pay Invoice"), so name F1 values are lower bounds. The
  `semantic` hook of `match_names` (LLM judge, as in the SoSyM 2026 protocol) is not enabled in this report.
- Plain associations are compared without direction (A–B equals B–A, multiplicities follow their ends); this was
  fixed after a manual check showed correct associations written the other way round being counted as errors.
- Test sources (except the 8 golden samples) come from the same synthetic pipeline as the training data, so they share
  its modelling style; the golden slice and the unseen-domain slice are the fairest indicators.
- Base 2-shot uses the two shortest train records as demonstrations; better-chosen demonstrations could score higher.
- Exact match is reported for completeness; for generation tasks it is not a meaningful target.


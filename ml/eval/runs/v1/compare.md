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


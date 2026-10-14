# uml_eval — evaluation of generated UML IR

Scores model output against gold diagrams (PLAN §9.1) and implements the GoldenUML protocol of Calamo, Mecella and
Snoeck, "Generating UML class diagrams as conceptual models through large language models" (SoSyM, 2026).

## Metrics

| Group | Metric |
|---|---|
| Format | JSON valid rate, lint pass rate |
| Entities | P/R/F1 for actors, use cases, classes, enums (normalised names, greedy fuzzy match ≥ 0.85, optional semantic matcher capped at the number of predictions) |
| Class detail | attribute F1 (name; name + type), method F1, on matched classes |
| Relations | use case and class relation F1, typed `(from, to, type)` and untyped |
| GoldenUML protocol | class F1, attribute F1 on `(class, attribute)` pairs, association F1, 5-point multiplicity score per association (1 for the association + 1 per correct lower/upper bound of each end), generalization F1 |

`id` attributes are ignored by the GoldenUML protocol (gold models omit identifiers).

## Suites

- `test_seed`: the 8 frozen golden test samples. `few_shot` samples are demonstrations only.
- `dir`: any directory of IR samples, e.g. the released test split.
- `goldenuml`: 45 human-made cases (GPL-3.0). The data is cloned from a pinned commit into a cache outside this
  repository and is never committed or used for training. Its repository also stores the raw outputs of the 21 LLMs
  of the study, so the published baselines can be re-scored with this exact scorer for a like-for-like table.

## Baselines

`--shots 0|2` builds prompts with the training builders of `uml_schema.prompts`; k-shot inserts k demonstration
exchanges from the few-shot golden samples. Two-step generation (use case, then class) as in the product.

```
py -m uml_eval goldenuml-fetch --cache %TEMP%\uml-eval-cache
py -m uml_eval predict --suite test_seed --base-url http://localhost:11434/v1 --model qwen3:8b --shots 2 --out preds.jsonl
py -m uml_eval score --suite test_seed --pred preds.jsonl --out report.json
py -m pytest -q tests
```

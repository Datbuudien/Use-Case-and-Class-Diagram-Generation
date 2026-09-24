# Paired Flash-Lite pilots — 2026-09-22 (incomplete)

## Current controlled pilot: generated-ID normalizer v1.1.0

Runs `datasets/raw/pilot-3.1-controlled-v3` and `datasets/raw/pilot-3.5-controlled-v6` use the same 50 saved
English requirements and current normalizer v1.1.0. Both have `pairedInputFingerprint`
`736eac6aafe949d82bf0002e2831940f60bb2e9edd8e4d6604a2386659f326f0`.

| Measure | 3.1 Flash-Lite v3 | 3.5 Flash-Lite v6 |
|---|---:|---:|
| Requirements available | 50/50 | 50/50 |
| Records decided | 1/50 | 1/50 |
| Accepted / rejected | 0 / 1 | 1 / 0 |
| IR-model calls / successful responses | 4 / 2 | 5 / 3 |
| All-provider calls / successful responses | 6 / 4 | 11 / 4 |
| All-provider accounted tokens | 15,880 | 17,291 |
| Sum of provider-call latency | 48,808 ms | 186,847 ms |
| Normalization records / accepted normalized samples | 1 / 0 | 0 / 0 |

On the one jointly decided job (`sample_100`), 3.5 accepted after class-size repair; 3.1 was rejected after two
repair rounds. Its final repair output still used compound Class IDs (`rel_c3_c4`, `con_c1_1`). Normalizer v1.1.0
accepts those forms for **new generation**, but repair output remains strict by policy. The initial rejected Class
body was not retained, so the ledger cannot prove which additional gate first triggered repair. The next job in
both runs is deferred after HTTP 503. This one pair is not enough to choose a model. Metadata health returned
HTTP 200 for 8/8 enabled endpoints; that did not predict generation availability. Local gates: 201 tests pass.
The v3/v6 manifest SHA-256 entries were rechecked against every listed artifact: 0 mismatches.

## Historical diagnostic: normalizer v1.0.0

### Protocol

- Compare `gemini-3.1-flash-lite` (`datasets/raw/pilot-3.1-controlled-v2`) with `gemini-3.5-flash-lite`
  (`datasets/raw/pilot-3.5-controlled-v5`) using the same 50 saved English requirements. Both have the identical
  `pairedInputFingerprint` `736eac6aafe949d82bf0002e2831940f60bb2e9edd8e4d6604a2386659f326f0`.
- Both runs used the same prompt/schema, generated-ID normalizer v1.0.0, strict JSON → Pydantic/lint → real
  PlantUML SVG gate, and the same repair/fallback chain. A scheduled record counts as **decided** only when a complete
  sample is accepted or rejected; a provider error leaving a checkpoint is neither.
- Historical 3.5 `pilot-3.5-controlled-v4` (6 decided, 3 accepted) and 3.1 `pilot-3.1-controlled-v1` (3 decided,
  0 accepted) are **excluded** from this controlled comparison because they predate the normalization policy.
- Reproduce the counters with `python -B -m pipeline report --dir <run-directory> --brief`. The health snapshot is
  `reports/health-v0-2026-09-22-pilot-resume.json`; metadata HTTP 200 is not generation-quota proof.

### Observed results

| Measure | 3.1 Flash-Lite | 3.5 Flash-Lite |
|---|---:|---:|
| Requirements available | 50/50 | 50/50 |
| Records decided | 1/50 | 1/50 |
| Accepted / rejected | 0 / 1 | 1 / 0 |
| Acceptance among decided | 0/1 (too small to compare) | 1/1 (too small to compare) |
| IR-model calls / successful responses | 9 / 2 | 5 / 3 |
| All-provider calls / successful responses | 16 / 4 | 11 / 4 |
| All-provider accounted tokens | 15,880 | 16,390 |
| Sum of provider-call latency | 71,710 ms | 232,350 ms |
| Normalization records / accepted normalized samples | 1 / 0 | 1 / 1 |

On the one jointly decided job (`sample_100`), the 3.1 Use Case passed after six constraint IDs `c1..c6` were
normalized to `k1..k6`. Its Class output was rejected after two repair rounds: relation IDs such as `rel_c3_c4`
and constraint IDs such as `con_c1_1` remain invalid because normalizer v1.0.0 intentionally handles only simple
mechanical prefixes. Strong repair models returned HTTP 503, and Gemma fallback did not correct these IDs.
The 3.5 run accepted the same complete sample after normalizing seven Class relation IDs `r1..r7` to `e1..e7`;
that sample also needed one class-size repair. Its next job is checkpointed after a Class timeout. The 3.1 ledger
includes one sandbox `ConnectError` from an earlier invocation; do not attribute that to model quality. The 3.5
ledger contains five HTTP 503s across IR/repair models and two transport timeouts.

## Interpretation and next action

The v1.0.0 pair and current v1.1.0 pair each have **only one jointly decided job**. No general acceptance,
latency, or token winner is defensible; keep the planning 70/30 weight unchanged. All checkpoints are resumable.
After provider recovery, run the current v3/v6 pair to `--n 50`, re-check matching
requirement fingerprints, then compare accepted/rejected counts, tokens, latency, repair and error-code distributions
on jointly decided jobs. Continue to the up-to-300 v0 batch only within actual quota. No raw accepted record is
train-clean until later judge/dedup/human-review stages.

Resume the current, policy-matched pair from the repository root (one command at a time because quota state is shared):

```powershell
python -B -m pipeline generate --n 50 --structured-model gemini-3.1-flash-lite --requirements-from ml/data-pipeline/datasets/raw/pilot-3.5-controlled-v4 --out ml/data-pipeline/datasets/raw/pilot-3.1-controlled-v3 --plantuml-jar "$env:TEMP\plantuml-1.2026.8.jar"
python -B -m pipeline generate --n 50 --structured-model gemini-3.5-flash-lite --requirements-from ml/data-pipeline/datasets/raw/pilot-3.5-controlled-v4 --out ml/data-pipeline/datasets/raw/pilot-3.5-controlled-v6 --plantuml-jar "$env:TEMP\plantuml-1.2026.8.jar"
```

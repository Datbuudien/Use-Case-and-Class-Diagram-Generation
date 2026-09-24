# Paired Flash-Lite pilot — 2026-09-23

## Protocol

- Runs: `datasets/raw/pilot-3.1-controlled-v4` and `datasets/raw/pilot-3.5-controlled-v7`.
- Both imported the same 50 immutable English requirements from `pilot-3.5-controlled-v4`; both report
  `pairedInputFingerprint=736eac6aafe949d82bf0002e2831940f60bb2e9edd8e4d6604a2386659f326f0`.
- The 18 jointly decided jobs have zero requirement-hash mismatches. Both runs also stopped on the same deferred nineteenth job.
- Both use schema 1.2, prompt 1.0.0, ID normalizer 1.1.0 and generation-repair normalization policy 1.0.0.
- Repair-response normalization is limited to synthetic drafts created in this pipeline. Existing user edit/repair remains strict.
- The gates are strict JSON → Pydantic/schema → diagram lint → sample lint → real PlantUML SVG render.

## Reproducible observed results

| Measure | Gemini 3.1 Flash-Lite | Gemini 3.5 Flash-Lite |
|---|---:|---:|
| Requirements staged | 50 | 50 |
| Jointly decided | 18 | 18 |
| Accepted / rejected | 14 / 4 | 16 / 2 |
| Acceptance among decided | 77.8% | 88.9% |
| First-pass / repaired accepted | 2 / 12 | 9 / 7 |
| Accepted with final ID normalization | 13 | 10 |
| Normalization lineage records | 36 | 18 |
| Primary Lite calls / responses | 39 / 39 | 38 / 38 |
| All-provider calls / responses | 106 / 72 | 68 / 52 |
| Accounted total tokens | 411,584 | 297,633 |
| Sum of provider-call latency | 1,462,643 ms | 802,149 ms |

Paired outcomes are: both accepted 13, both rejected 1, only 3.1 accepted 1, and only 3.5 accepted 3. On this small
matched set, 3.5 has an 11.1 percentage-point higher observed acceptance, 27.7% fewer accounted tokens and 45.2% less
cumulative provider latency. These are pilot observations, not a general model-quality claim: 18 cases are too few, cover only
the beginning of the taxonomy, and repair-provider availability/order affects the cost and latency totals.

The 3.1 terminal errors were two `unknown-type` cases, one forbidden-prose response and one `missing-target` case. The 3.5
terminal errors were two unresolved `size-mismatch` cases. ID normalization is fully auditable through raw/normalized hashes and
ordered changes; neither model's raw output was silently admitted.

## Provider blocker and decision

The commands requested 50 records per model and resumed append-safely several times. They stopped at 18/50 decided for each
because the nineteenth job needed repair while the eligible repair/fallback chain repeatedly returned HTTP 503 or transport
timeouts and entered cooldown. Gemini 3.5 Flash reached the local 90% daily-request reserve. Both Lite generators remained READY;
the blocker was downstream repair availability. No output was fabricated and no incomplete job was counted as rejected.

Keep the configured 70/30 split in favor of 3.5 Flash-Lite: the direction matches the paired observation, but the pilot is not
large enough to justify a new weight. Do not start the 300-record batch until the 50/50 paired pilot can continue after provider
recovery. The 30 accepted raw records are schema/lint/render clean but are **not train-clean** until judge, dedup and human review.

Recompute the summaries without an API call:

```powershell
python -B -m pipeline report --dir datasets/raw/pilot-3.1-controlled-v4 --brief
python -B -m pipeline report --dir datasets/raw/pilot-3.5-controlled-v7 --brief
```

Both manifests list six hashed run artifacts; an independent SHA-256/byte-count check found zero mismatches. Local gates at this
checkpoint: 204 tests passed; 11/11 generated samples, frozen fingerprint, 116 contract files and 45 visual artifacts are current.

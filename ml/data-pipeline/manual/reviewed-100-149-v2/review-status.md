# Candidate-v2 review status — 2026-09-26

## Data proof

- Immutable source: candidate-v1 manifest `c979f222...bba3`; requirements changed: 0/50.
- Current manifest SHA-256: `0ed83fba6057d66c2edf4fbc142533eb80abd940707e9b38c8972190ee590b62`.
- Strict verification: 50 Samples, 100 diagrams, 432 methods, 887 constraints.
- Pinned PlantUML 1.2026.8 (`5e1ecfa8...c462`): 100/100 real renders passed.
- Repair provenance: `repair_ledger.jsonl`; original v1 and evidence remain unchanged.

## Independent judge evidence

- Gemini 3.5 Flash-Lite: 50 verdicts, 50 accepted, 0 rejected, 0 response failures.
- Gemini 3.1 Flash-Lite: 50 verdicts, 22 accepted, 28 rejected, 0 response failures.
- Both screens use prompt/schema version 1.0.1 and store raw responses, hashes, tokens and timestamps.
- Risk v1: 50/50 require strong review; reasons include 15 large, 27 high-relation, 15 high-constraint,
  5 borderline, 5 warning, and the agent-repair origin for all records.
- Strong Flash: `sample_100` and `sample_101` accepted; all four strong endpoints then returned HTTP 503 on
  `sample_102`, so 47 later samples were not attempted in that invocation.
- Fail-closed Gemma fallback was allowed only for attempted/unresolved `sample_102` and accepted it.
- Generated adjudication: **3 accepted, 0 rejected, 47 unresolved**. Dedup/promotion are blocked.

The pre-final judge runs under `superseded-pre-final/` target an older manifest and are audit history only.

## Dedup decision

- Dedup v1.2: cosine > 0.92 queues human review and never deletes automatically.
- Exact requirements or 5-shingle Jaccard >= 0.90 are the only automatic duplicate edges.
- Human decisions still needed for the previously uncertain pairs `114/117` and `128/131`.

## Continuation 2026-09-26 (strong resume, human decisions)

- Strong resume at 11:13-12:06 UTC: `sample_102..105` accepted by strong Flash; every strong verdict so far is 25/25.
  Most other requests returned HTTP 503 "high demand"; failed calls count against the local daily reserve.
- Adjudication now accepts a later strong verdict over an earlier agreeing fallback (`sample_102`); disagreement stays fatal.
  Regenerated adjudication: 6 accepted, 0 rejected, 44 unresolved.
- Human decisions (2026-09-26): release validation fraction **10%**; if strong Flash still fails after the Pacific
  2026-09-27 quota, use the Gemma fallback for samples with an unresolved strong attempt. Before that quota ends, each
  never-attempted sample receives exactly one pinned strong attempt, so fallback eligibility follows the existing rule.
- Added `review-packet`, `release` and `verify-release` (human-gated, immutable, grouped split). A dry run on the real 50
  samples in a temporary directory produced 45/5 samples, 90/10 records and 100/100 strictly re-parsed targets.

## Closed 2026-09-27

Candidate-v2 evidence is closed: final adjudication 43 accepted, 1 rejected (`sample_116`), 6 unresolved. The independent AI
review found material defects in 20 v2 files, so work continues in `../reviewed-100-149-v3/` (see its `review-status.md`).
Do not resume judging or promotion from this directory.

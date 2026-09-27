# AI-W2 handoff — candidate-v3 update 2026-09-27

## Built
- W2.1-W2.3 remain complete: schema package, frozen golden samples, prompts, PlantUML API and contract.
- Candidate-v2 judging finished within provider limits; its evidence is closed and superseded by candidate-v3.
- Independent AI review of all 50 v2 samples (review delegated by the project owner): 30 accept, 20 fix.
- Candidate-v3: 20 repaired files, 30 byte-identical copies, unchanged requirements, repair ledger.
- `verify_reviewed_v3.py` restores taxonomy-range and unused-actor checks that v2 lacked (caught `sample_144`).
- `adjudicate-carried`: unchanged files keep their v2 decision; repaired files need a strong verdict for the new hash.
- `review-packet`, `review-apply` (hash-bound recorded review) and `release`/`verify-release` (immutable, grouped
  10% split, `--review-kind human|ai-delegated` recorded so an AI review is never labelled human).
- Adjudication accepts a later strong verdict over an earlier agreeing fallback; disagreement stays fatal.
- Dedup excludes judge-rejected samples once nothing is unresolved; unresolved still blocks.
- `ml/data-pipeline/.gitattributes` pins LF: with `core.autocrlf=true` a checkout would otherwise rewrite
  hash-bound samples/evidence and break every hash check (committed v1/v2 evidence included).

## How to run / actual results
- `python -B -m pytest ml/data-pipeline/tests -q -p no:cacheprovider` -> 85 passed.
- `python -B -m pytest ml/schema/tests -q -p no:cacheprovider` -> 144 passed; generate/freeze/contract OK;
  samples-v1.5 fingerprint `7e0279f7...45cc`; 116 contract files; 45 visual artifacts valid.
- `repair_reviewed_v3.py --check` -> OK, 20 changed / 30 unchanged; `build_ai_review.py --check` -> OK.
- `verify_reviewed_v3.py --plantuml-jar <pinned 1.2026.8>` -> 50 samples, 100/100 real renders, 432 methods,
  890 constraints, PASS.
- v2 strong: 103 attempts (70 HTTP 503), 33 verdicts (32 accepted; `sample_116` rejected). Four reserve calls
  (one per model, 146-149) all HTTP 503; one reserve request per model left unused.
- v2 Gemma fallback: 29 attempts (6 HTTP 500), 12 accepted, 11 strict-parse failures (Markdown-fenced JSON).
- Final v2 adjudication: 43 accepted, 1 rejected, 6 unresolved (130,132,135,139,143,148).

## Not done
- v3 strong judging for 20 repaired + 5 unresolved samples needs the 2026-09-28 07:00 UTC quota reset; then
  fallback per rule, `adjudicate-carried`, dedup, review packet + `review-apply`, release `uml-v1.0.0`.
- No dataset version exists yet; nothing is train-clean. Gemma often fences JSON, so fallback cannot rescue
  every sample if strong stays at HTTP 503.
- Paired pilots remain 18/50/model; the 300-seed batch and AI-W3 have not started.

## Decisions / open questions
- Owner decisions: validation 10%; reserve calls exactly as assigned; `sample_116` repaired, not overridden;
  AI review replaces manual CSV and is recorded as `ai-delegated`, never as human review.
- All 22 similarity pairs are kept (different sizes/workflows) and stay in one split each.
- Strong verdicts so far are almost all 25/25; judges are weak evidence, the recorded review is the real gate.

## Contract changes for the web track
- None. Schema v1.2, prompt APIs, PlantUML API and exported contract are unchanged; `Web/**` untouched.

## Proposed commits
- `fix(data): pin LF for hash-bound pipeline data` — `ml/data-pipeline/.gitattributes`, LF review CSVs.
- `feat(data): add carried adjudication, recorded review and review-kind releases` — adjudication/dedup/
  human_review/release/CLI + tests.
- `data(ai): close candidate-v2 judge evidence` — v2 strong/fallback evidence, adjudication, status.
- `data(ai): add candidate-v3 repairs and independent AI review` — `manual/reviewed-100-149-v3/**`.
- `docs(ai): record candidate-v3 status and release steps` — README, AGENTS, this handoff.

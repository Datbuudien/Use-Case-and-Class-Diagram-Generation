# UML synthetic-data pipeline

## Pipeline v1 agent layer (AI-W4.1 / AI-W4.1a)

The v1 agent boundary lives alongside the retained v0 worker fallback. Frozen assets are under `agents/`; `manifest.json`
binds `agent-assets-v1.5`: rubric v1, the strict R1-R8 verdict schema, shared judge prompt/focus lines, worker tasks,
the agy completion schema, and three light-review prompts to one aggregate SHA-256. Every v1 worker/judge provenance row records that asset version and hash plus pipeline,
agent, pinned model, CLI version, role, attempt/round, fallback reason, prompt/input/output/verdict hashes, duration, exit code,
state, status, and available CLI usage metadata.

`config/agents.yaml` pins the official `agy-headless` worker to `gemini-3.8-flash-high` / effort `high`, `gpt-5.6-sol`
at reasoning effort `medium` for `codex-exec`, and `claude-opus-5-5` at effort `medium` for `claude-p`.
Override binary discovery with `AGY_BIN`, `CODEX_BIN`,
`CLAUDE_BIN`, or `ANTIGRAVITY_BIN`; override external scratch placement with `UML_AGENT_WORKSPACE_ROOT` or the doctor flag.
Worker and judge working directories must be outside the repository. Codex runs ephemeral/read-only with shell, unified exec,
browser, computer use, apps, and plugins disabled. Claude runs with `--tools ""`, safe mode, and no session persistence.
Invalid verdicts retry once and then become `judge_error`; quota/auth failures defer work through explicit states.

Run the real environment check without starting a batch or changing a dataset:

```powershell
python -B -m pipeline agents doctor --workspace-root "$env:TEMP\uml-pipeline-agents"
```

The doctor performs a real `agy -p` structured-output smoke and asks each judge from an empty directory to list/read a secret
probe file. It passes only when agy returns the exact `structured_output` contract and both judges return strict verdicts without
the secret. Use `--skip-judge-probes` to repeat only the worker smoke without spending judge quota.

`AgyHeadlessWorker` creates immutable inbox/context/outbox workspaces and invokes `agy` with pinned model/effort,
`--output-format json`, and `--json-schema`. It reads only `structured_output`, copies validated files into the run tree,
preserves completed jobs, retries each unfinished job once, then invokes `api-v0` only for that job. Quota/login failure falls
back all pending jobs directly. The disabled `antigravity-file` GUI inbox/outbox adapter remains a last-resort manual fallback.
Workers never receive verdicts, scores, or judge identities. Fake worker/judge and fake CLI paths are test-only.

## Pipeline v1 orchestrator (AI-W4.2)

`orchestrate` creates an ignored, single-writer run tree under `runs/<id>/`. Each source is checkpointed through worker,
gate, review and adjudication states; worker and semantic fix rounds are capped at two. Codex and Claude run concurrently
with each other but sequentially within their own queues. Daily caps and run windows come from `config/orchestrator.yaml`;
an unavailable judge parks only its queue and is never substituted. Agy failures retry the affected job once and then use
the retained API-v0 worker fallback for that job only.

P1 dual-reviews the first 300 sources. P2 routing uses the shared deterministic risk rule, source-id-hash primary judge,
every repaired source and a seeded 10% secondary sample. About one hidden canary is mixed into every ten review packets.
Canary keys are written only below a disjoint private root; canaries never enter accepted/rejected source outputs. Clean
controls receive one confirmation review before a rejection counts. Phase transitions, review receipts and provenance are
hash-bound and resume-safe.

Run the offline fake flow, full model-change calibration, and the bounded real PoC as follows:

```powershell
python -B -m pipeline orchestrate --run fake_w42 --sources 10 --canaries 2 --fake
python -B -m pipeline orchestrate --run canary_calibration --sources 0 --canaries 40 --workspace-root "$env:TEMP\uml-pipeline-agents" --private-root "$env:TEMP\uml-pipeline-private"
python -B -m pipeline orchestrate --run poc_w42 --sources 10 --canaries 2 --workspace-root "$env:TEMP\uml-pipeline-agents" --private-root "$env:TEMP\uml-pipeline-private" --plantuml-jar "$env:TEMP\plantuml-1.2026.8.jar"
python -B -m pipeline orchestrate --run poc_w42 --sources 10 --canaries 2 --workspace-root "$env:TEMP\uml-pipeline-agents" --private-root "$env:TEMP\uml-pipeline-private" --plantuml-jar "$env:TEMP\plantuml-1.2026.8.jar" --resume
```

Resume must repeat the same source/canary/config inputs. Exit code 2 with manifest status `parked` is a checkpoint, not an
acceptance failure: wait for the configured judge window or quota reset, then issue the exact `--resume` command. Do not
start a second run for the same seeds. Metrics in `manifest.json` include real review minutes/tokens when reported by the
CLIs, gate-fail/fix/disagreement counts and the worker trigger mode.
When the owner explicitly authorizes judges to run outside their configured windows, add `--ignore-judge-windows`; the
override is recorded in the run manifest and daily caps remain enforced.

## Targeted data v3 (W8)

Built only because the W8 decision record (`ml/eval/reports/w8-v3-decision.json`) says `v3-required`. Each step reloads
the focus from `config/focus.yaml`, which refuses any other gate outcome and binds the record's SHA-256. The data only
targets the decision's failure families: add-only and cascading use case edits, orphan use cases, enums in
associations and undeclared types. Everything is additive over `uml-v1.1-candidate`: its sources, derived records and
sweep results are copied byte for byte and only appended to, so the frozen test split rebuilds byte-identically.

```powershell
# 1. focused sources: agy worker with teaching + the focus text, Claude as the only judge (ids sample_150..199)
python -B -m pipeline orchestrate --run w8_v3_targeted --sources 50 --first-index 490 --focus w8-v3-product-failures --only-judge claude --workspace-root "$env:TEMP\uml-pipeline-w8_v3_targeted" --plantuml-jar "$env:TEMP\plantuml-1.2026.8.jar" --ignore-judge-windows
# 2. admit them (near-golden, duplicate and test-leak checks; seeded 10% validation)
python -B -m pipeline assemble-targeted --base datasets/uml-v1.1-candidate --runs w8_v3_targeted --out datasets/uml-v1.2-candidate --focus w8-v3-product-failures --seed uml-v1.2
# 3. multiplicity sweep on the new sources only
python -B -m pipeline sweep-multiplicity --dataset datasets/uml-v1.2-candidate
python -B -m pipeline apply-sweep --dataset datasets/uml-v1.2-candidate --curation curation/train-multiplicity-v3-targeted.json --targeted-only
# 4. targeted edit/repair records, agy instructions, Claude light review
python -B -m pipeline derive-targeted --dataset datasets/uml-v1.2-candidate --focus w8-v3-product-failures --seed uml-v1.2-targeted
python -B -m pipeline phrase-edits --dataset datasets/uml-v1.2-candidate --workspace-root "$env:TEMP\uml-pipeline-w8_v3_targeted"
python -B -m pipeline review-derived --dataset datasets/uml-v1.2-candidate --which edits
# 5. release and prove it is additive, test-frozen and non-leaking
python -B -m pipeline release-v1 --dataset datasets/uml-v1.2-candidate --out datasets/uml-v1.2.0 --version uml-v1.2.0
python -B -m pipeline verify-targeted --release datasets/uml-v1.2.0 --base-release datasets/uml-v1.1.0 --candidate datasets/uml-v1.2-candidate
```

Targeted repairs are structural: their `errors` are exactly the lint of the broken diagram, as at runtime, and their
target is the accepted diagram. An orphan repair restores the association or include/extend that connected the use
case; it never deletes the use case. Results and counts: `reports/w8-v3-data.md`.

## Requirements writer pairs (W15.3)

`writer-v1.0.0` trains the small model that turns what a user types into a requirements text. Targets are the real
requirements texts of `uml-v1.1.0` (one per `sourceId`; train sources give train pairs, validation sources validation
pairs, the test split is never opened); only the inputs are synthetic. A teacher reached through agy (print mode,
stream-json on stdin, a new empty workspace per call; no API key) writes, for a batch of six sources of one language
per call, a very short request (4–15 words) and a short request with a few details (15–40 words), and for half of the
sources (fixed by hash per split and language) 1–3 clarifying questions with the user's answers. Each source gives the
pairs `short`, `detailed` and, for that half, `short+answers` (the questions are asked about the short request).

The filters were fixed before generating, in `writer/filters.json` (with the teacher prompt `writer/teacher.md`; a run
refuses to resume when either changes): language, word limits, no run of 8 words copied from the text, no
software-modelling words (a word the text itself uses, such as school classes, is allowed). A rejected source is asked
again with the reasons, in a later batch, at most three times. Records are rendered from `ml/prompts/writer_ft.json`,
the one prompt file that training reads and the serving side loads, copied byte for byte into the release.

```powershell
python -B -m pipeline writer env       # isolation checks, no model call
python -B -m pipeline writer run --jobs 3 --wait   # resumable; parks on quota until agy's reset
python -B -m pipeline writer status
python -B -m pipeline writer release   # datasets/writer-v1.0.0: train/validation jsonl, writer_ft.json, report.md, manifest
python -B -m pipeline writer verify    # hashes, rendering from writer_ft.json, targets = the source texts
```

The data pipeline's worker model (`config/agents.yaml`) is no longer offered by agy, so the teacher is set on the
command line (`--model`, default `gemini-4-hydrogen-medium`; agy model names carry the effort and refuse `--effort`).
`report.md` in the release holds the counts, the rejects per filter and ten random pairs. Training:
`ml/finetune/kaggle_train_writer_v1.ipynb` (`ml/finetune/runs/writer-v1/README.md`).

## Retained pipeline v0 worker fallback

This package builds English requirements and canonical UML IR through a resumable, auditable multi-model router. It never changes
the frozen golden samples. Diagram prompts come only from `uml_schema.prompts`; accepted model output is strict IR JSON. For
new diagram generation, it applies the shared `uml_schema.normalize_generated_ids` helper before schema/lint. The same helper
is applied to repair responses only when their parent is a newly generated synthetic draft. It repairs only unambiguous
relation/constraint IDs, not entity IDs or semantic errors. Product edit/repair of existing user diagrams remains strict.
This offline-only acceptance policy is versioned as `GENERATION_REPAIR_NORMALIZATION_VERSION = "1.0.0"` in run manifests.

## Install and offline verification

```powershell
python -m pip install --no-build-isolation -e "ml/schema[dev]"
python -m pip install --no-build-isolation -e "ml/data-pipeline[dev]"
python -B -m pytest ml/data-pipeline/tests -q -p no:cacheprovider
python -B -m pipeline generate --n 12 --out ml/data-pipeline/datasets/raw/dry-run --fake
```

The fake provider is deterministic and exercises routing, prompt composition, strict validation, PlantUML source generation,
attempt lineage, manifests, checkpoints and idempotent resume without a network call. Pass `--plantuml-jar <path>` to also
render each Use Case/Class diagram to SVG as a syntax gate; a missing or failed JAR stops/rejects the run.

## Corrected 50-sample candidate set

`manual/reviewed-100-149-v2/manifest.json` indexes the current 50 corrected candidates. The IDs begin at 100, so this range is
not 150 samples. The original `reviewed-100-149/` set and judge/dedup evidence are retained as superseded audit history after
the independent Claude review found recurring semantic defects. Requirements are byte-identical between v1 and v2; every v2
source/target hash and repair note is outside the IR in `repair_ledger.jsonl`. Verify the deterministic rebuild and all diagrams:

```powershell
python -B manual/reviewed-100-149-v2/repair_reviewed_v2.py --check
python -B manual/reviewed-100-149-v2/verify_reviewed_v2.py --plantuml-jar "$env:TEMP\plantuml-1.2026.8.jar"
```

The manifest intentionally remains `candidate-v2-pending-independent-review-judge-dedup-human-approval`; it is not train-clean.

Run the resumable semantic judge separately from generation. The screen tier uses the two Flash-Lite models for all candidates;
the strong tier is reserved for selected risky or disputed IDs. Every assessment is structured JSON, and the system—not the
model—applies the fixed rule: accept only when there are no critical issues and all five scores are at least 4.

```powershell
python -B -m pipeline judge --tier screen --judge-model gemini-3.5-flash-lite --dataset manual/reviewed-100-149-v2 --out manual/reviewed-100-149-v2/judge-screen-3.5-final
python -B -m pipeline judge --tier screen --judge-model gemini-3.1-flash-lite --dataset manual/reviewed-100-149-v2 --out manual/reviewed-100-149-v2/judge-screen-3.1-final
python -B -m pipeline risk --dataset manual/reviewed-100-149-v2 --screen-dir manual/reviewed-100-149-v2/judge-screen-3.5-final --out manual/reviewed-100-149-v2/risk-final
python -B -m pipeline judge --tier strong --risk-dir manual/reviewed-100-149-v2/risk-final --dataset manual/reviewed-100-149-v2 --out manual/reviewed-100-149-v2/judge-strong-final
python -B -m pipeline judge --tier fallback --strong-evidence manual/reviewed-100-149-v2/judge-strong-final --sample-ids <unresolved-attempted-ids> --dataset manual/reviewed-100-149-v2 --out manual/reviewed-100-149-v2/judge-fallback-final
python -B -m pipeline adjudicate --dataset manual/reviewed-100-149-v2 --primary-dir manual/reviewed-100-149-v2/judge-screen-3.5-final --cross-dir manual/reviewed-100-149-v2/judge-screen-3.1-final --risk-dir manual/reviewed-100-149-v2/risk-final --strong-dir manual/reviewed-100-149-v2/judge-strong-final --fallback-dir manual/reviewed-100-149-v2/judge-fallback-final --out manual/reviewed-100-149-v2/adjudication.json
```

Fallback is fail-closed: every selected ID must have at least one strong attempt and no strong verdict. If strong capacity later
returns and judges a fallback ID, the strong verdict takes precedence; a disagreeing fallback verdict makes adjudication fail. Judge output stores raw
responses, timestamps, append-only attempts and invocation history; the adjudicator rejects missing, contradictory or hash-drifted
evidence. Resume uses the same output directory and skips completed sample IDs.

After fully accepted adjudication, run dedup v1.2. Cosine `> 0.92` creates a mandatory human-review queue and never deletes a
record. Only exact requirements or independently near-verbatim 5-shingle Jaccard `>= 0.90` are automatic duplicate edges. This
removes the inert v1.1 confirmation rule without treating same-domain semantic similarity as deletion authority.

```powershell
python -B -m pipeline dedup --dataset manual/reviewed-100-149-v2 --adjudication manual/reviewed-100-149-v2/adjudication.json --out manual/reviewed-100-149-v2/dedup-final
# Add --offline to prove the deterministic local fallback without an API call.
```

Dedup refuses to run while adjudication has rejected or unresolved samples. It never marks data train-clean; human approval,
the two uncertain v1 pairs (`114/117`, `128/131`), and dataset versioning remain separate gates.

## Human review and dataset versions

PLAN §8.2 [7] requires a review decision for a 10% random sample and for every high-risk/borderline sample. `review-packet`
writes that queue without API calls. Every accepted sample marked `riskRequiredStrong`, every borderline judge result, the
seeded random sample (lowest `sha256("<seed>:<sampleId>")`) and both members of every dedup review pair get a row in
`sample_decisions.csv`; every dedup review pair gets a row in `pair_decisions.csv`. Judge issues are copied as hints only.

A repaired candidate version is adjudicated with `adjudicate-carried`: a file that is byte-identical to the base version keeps
its base decision, while a repaired file needs a strong verdict for its new hash (or a validated fallback after an unresolved
strong attempt). This keeps valid evidence without ever transferring a verdict to changed content.

```powershell
python -B manual/reviewed-100-149-v3/repair_reviewed_v3.py --check
python -B manual/reviewed-100-149-v3/verify_reviewed_v3.py --plantuml-jar "$env:TEMP\plantuml-1.2026.8.jar"
python -B -m pipeline adjudicate-carried --dataset manual/reviewed-100-149-v3 --base-dataset manual/reviewed-100-149-v2 --base-adjudication manual/reviewed-100-149-v2/adjudication.json --strong-dir manual/reviewed-100-149-v3/judge-strong-final --fallback-dir manual/reviewed-100-149-v3/judge-fallback-final --out manual/reviewed-100-149-v3/adjudication.json
python -B -m pipeline review-packet --dataset manual/reviewed-100-149-v3 --adjudication manual/reviewed-100-149-v3/adjudication.json --dedup-dir manual/reviewed-100-149-v3/dedup-final --out manual/reviewed-100-149-v3/human-review --seed AI-W2.4-human-review-v1
python -B ../schema/visualize_samples.py --input-dir manual/reviewed-100-149-v3/accepted --output-dir manual/reviewed-100-149-v3/human-review/gallery --plantuml-jar "$env:TEMP\plantuml-1.2026.8.jar"
```

A reviewer fills `decision` (`accept`/`fix`/`reject`; pairs `keep_both`/`drop_left`/`drop_right`), `reviewer` and `reviewedAt`;
`fix`/`reject` also need `notes`. The packet refuses to overwrite recorded decisions. `review-apply` fills the rows from a JSONL
record instead; every sample row must name the exact candidate hash that was reviewed and every required row must be covered.

`release` builds an immutable version only when every required row is decided and the packet is still bound to the current
candidate manifest, adjudication and dedup hashes. Only `accept` samples that passed adjudication and dedup are included.
`--review-kind` is mandatory: `human`, or `ai-delegated` when the project owner delegated the review to an AI reviewer; the
kind and reviewers are written to the manifest and README and an AI review is never presented as human review. Split
assignment is deterministic and keeps each `keep_both` pair in one split. Each sample yields a Use Case and a Class record
whose system/user messages come unchanged from `uml_schema.prompts` and whose assistant message is the canonical IR.

```powershell
python -B -m pipeline review-apply --review-dir manual/reviewed-100-149-v3/human-review --record manual/reviewed-100-149-v3/ai-review-decisions.jsonl
python -B -m pipeline release --dataset manual/reviewed-100-149-v3 --adjudication manual/reviewed-100-149-v3/adjudication.json --dedup-dir manual/reviewed-100-149-v3/dedup-final --review-dir manual/reviewed-100-149-v3/human-review --out datasets/versions/uml-v1.0.0 --version uml-v1.0.0 --validation-fraction 0.1 --seed AI-W2.4-split-v1 --review-kind ai-delegated
python -B -m pipeline verify-release --dir datasets/versions/uml-v1.0.0
```

## Live operation

Live calls read `GEMINI_API_KEY` from the environment or an ignored `.env.gemini.local` file. The key is sent only in the
`x-goog-api-key` header and is never printed, persisted in pipeline artifacts or committed.

```powershell
python -B -m pipeline health
python -B -m pipeline generate --n 300 --out ml/data-pipeline/datasets/raw/v0 --plantuml-jar <path-to-plantuml.jar>
```

For controlled live pilots, keep each output directory separate and force exactly one structured model:

```powershell
python -B -m pipeline generate --n 50 --structured-model gemini-3.5-flash-lite --out ml/data-pipeline/datasets/raw/pilot-3.5 --plantuml-jar <path-to-plantuml.jar>
python -B -m pipeline generate --n 50 --structured-model gemini-3.1-flash-lite --requirements-from ml/data-pipeline/datasets/raw/pilot-3.5 --out ml/data-pipeline/datasets/raw/pilot-3.1 --plantuml-jar <path-to-plantuml.jar>
```

Run the pilots sequentially: `--requirements-from` requires all 50 source requirements stages and preflights them before
any model call, so both Lite models see exactly the same inputs. The live CLI uses one ignored shared quota checkpoint at
`datasets/raw/.provider-state.json` across output directories; `--quota-state` can override it. This state contains no key or
prompt content. Do not run separate live CLI processes concurrently against the same quota file. The 90% limits are based on
configured planning values plus observed local usage, not an API-provided live quota reading.
For a large paired pilot, first run `generate --requirements-only --n 50 --out <first-pilot-dir>`; it prepares the common
requirements bank without spending any IR-model calls. Run the two model pilots in alternating `--n 10`, `--n 20`, ...
increments if strong-repair quota is tight. `--n` is a count of scheduled seeds, **not** a promise of that many accepted samples.
`python -B -m pipeline report --dir <pilot-dir> --brief` recomputes the decided/first-pass/repaired funnel, model calls,
tokens, latency and paired-input fingerprint from JSONL without contacting Google.

Live generation waits through minute-level cooldowns while retaining one complete ordered attempt ledger. Daily exhaustion still
stops or falls back according to the role configuration. Requirements, Use Case, Class and final-repair stages are checkpointed,
so an interrupted job resumes without repeating completed provider calls.

Model ids, roles, capabilities, planning quotas and fallback priority live in `config/models.yaml`. Dashboard limits are planning
inputs; health/probe results and observed errors are the run evidence. RPM/TPM cooldown stops the current job for later resume;
daily exhaustion, 404 and exhausted 5xx retries may move to the next compatible model.

Outputs are `samples.jsonl`, `rejects.jsonl`, `attempts.jsonl`, `normalizations.jsonl` (only if used), `stages.jsonl`,
`checkpoint.json` and `manifest.json`. Normalization records keep raw model text, canonicalized diagram, ordered ID changes,
version and both hashes outside the IR/training target. Jobs and
stages are idempotent by stable id; physical API attempts have unique ids so resumed calls remain in the ledger. Raw accepted
samples are schema/lint/PlantUML-clean only, **not yet semantic-clean training data**. Judge, dedup and human review are later
gates. The current live measurements and quota blockers are recorded in `reports/v0.md`.

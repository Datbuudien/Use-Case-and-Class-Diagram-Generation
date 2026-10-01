# UML samples — schema v1.2 (dataset `samples-v1.7`)

11 English samples (requirements → Use Case JSON + Class JSON): the 10 revised after the v1.1 audit (2026-09-15)
plus `sample_011`, a new **small** held-out sample so the test seed covers every size.

Status: **frozen golden seed** since 2026-09-16; re-frozen as `samples-v1.7` on 2026-09-30 (round 8 below). The semantic content is locked by fingerprint `6cc01df2975c5cd56109ba055f635a08a65c43192ad78c81435406032e6dbae1`.

## Files

| File | Role |
|---|---|
| `pyproject.toml` | Installable `uml_schema` package metadata; Python ≥ 3.11, Pydantic v2, and a `dev` pytest/JSON-Schema extra. |
| `uml_schema/models.py` | **Executable schema.** Pydantic v2 models, `extra="forbid"`, strict types, ID/name/type/multiplicity formats. |
| `uml_schema/lint.py` | `lint(sample)`, `lint_usecase(diagram)` and `lint_class(diagram)`. Shape/type errors use code `schema`; public lint functions never raise. |
| `uml_schema/__init__.py` | Stable public imports: schema/lint APIs, PlantUML renderer, prompt builders and `PROMPT_VERSION`. |
| `uml_schema/plantuml.py` | Layout-free `render(...)` API shared by visualization, data validation and product export. |
| `uml_schema/id_normalization.py` | Versioned, generation-only canonicalization of unambiguous relation/constraint IDs; never changes frozen samples. |
| `uml_schema/prompts.py` | Deterministic usecase/class/edit/repair message builders; loads the one versioned prompt spec in `ml/prompts/`. |
| `uml_schema/export_contract.py` | Deterministically exports/checks the cross-language JSON Schema, Gemini and lint-parity contract. |
| `uml_schema/verify_gemini_contract.py` | Makes one real structured-output proof call per diagram; reads credentials only from the environment or ignored local file. |
| `contract/` | Generated Draft 2020-12 schemas, Gemini structured-output variants, complete diagram parity fixtures, rule map and SHA-256 manifest. |
| `samples_src.py` | **Source of truth** for the samples. Edit here, then regenerate. |
| `generate.py` | Safe default is check-only. It lints the complete batch, detects drift/strays and stages output before replacement; writing into this frozen release requires explicit `--write --force-frozen`. |
| `generate_and_lint.py` | Backward-compatible wrapper for `generate.py`, `uml_schema.lint` and `samples_src.py`; the retired schema-v1.1 generator can no longer overwrite this release. |
| `tests/test_samples.py` | Pytest suite: 11 positive fixtures, full pre-move lint parity snapshots, generator/freeze/manifest regressions and 43 negative mutations. |
| `tests/test_lint.py` | Backward-compatible, collection-safe runner for `test_samples.py`; retained for older commands. |
| `samples/` | Eleven canonical JSON files, `samples.jsonl`, `split_manifest.json`, and `freeze_manifest.json`. |
| `requirements.txt` | Compatibility dependency list; new environments should install `.[dev]`. |
| `freeze_dataset.py` | Creates/verifies the normalized SHA-256 lock without depending on line endings or JSON formatting. |
| `samples/freeze_manifest.json` | Frozen release record: version/date/count, per-sample hashes, split/JSONL hashes and aggregate dataset fingerprint. |
| `visualize_samples.py` | Generates 22 PlantUML sources and renders them to SVG with PlantUML itself; `--check` detects missing, stale or stray artifacts. |
| `visualizations/` | Offline review gallery plus Use Case/Class `.puml` and `.svg` artifacts for all 11 samples. |

```bash
cd <repository root>
python3 -m pip install -e "ml/schema[dev]"
python3 ml/schema/generate.py --check                 # CI gate 1 (also the safe default)
python3 -m pytest ml/schema/tests -q                  # CI gate 2
python3 ml/schema/visualize_samples.py --plantuml-jar <path/to/plantuml.jar>
python3 ml/schema/visualize_samples.py --plantuml-jar <path/to/plantuml.jar> --check  # CI gate 3
python3 ml/schema/freeze_dataset.py --check           # CI gate 4
python3 -m uml_schema.export_contract --check         # CI gate 5
```
All five gates exit non-zero on failure. Visualization additionally requires Java and a PlantUML jar; `PLANTUML_JAR` or a `plantuml` command on `PATH` may be used instead of `--plantuml-jar`.

The legacy commands `python3 ml/schema/generate_and_lint.py --check` and `python3 ml/schema/tests/test_lint.py` remain supported, but new automation should call the five gates above directly. For a deliberately versioned dataset update, bump `datasetVersion`, run `python3 ml/schema/generate.py --write --force-frozen`, review all gates/artifacts, then replace the lock with `python3 ml/schema/freeze_dataset.py --write --frozen-on YYYY-MM-DD --force`. The freeze tool rejects changed content under an unchanged dataset version.

For an optional live Gemini contract proof, copy `.env.gemini.example` to the Git-ignored `.env.gemini.local`, set
`GEMINI_API_KEY`, then run `python3 -m uml_schema.verify_gemini_contract`. The key is sent only in the `x-goog-api-key`
header and is never printed or placed in a URL. The current proof default is `gemini-3.6-flash`; use `--model`
to override it. Prefer a shell/CI secret environment variable outside local development.

The canonical SVGs were rendered with the official [`plantuml-1.2026.8.jar`](https://github.com/plantuml/plantuml/releases/download/v1.2026.8/plantuml-1.2026.8.jar), SHA-256 `5e1ecfa8ecd32c90b03bbf3b1eb6f020943f98ab0fcf4032be31a0002ee2c462`; use that pinned version for byte-for-byte `--check`. The class diagrams show nullable types with `?`, derived attributes with `/`, static members underlined, defaults after `=`, element/relation IDs, multiplicities, relation kinds and every class constraint. Use Case diagrams show actor kinds, element/relation IDs, descriptions, `include`/`extend` conditions and every use-case constraint. Open `visualizations/index.html` to review requirements and both diagrams together.

### Public rendering and prompt APIs

```python
from uml_schema import PROMPT_VERSION, ID_NORMALIZER_VERSION, normalize_generated_ids, plantuml
from uml_schema.prompts import (
    build_usecase_messages, build_class_messages,
    build_edit_messages, build_repair_messages,
)

plantuml.render(diagram_type, ir, title="...", subtitle=None, show_ids=True, legend=True)
build_usecase_messages(requirements)
build_class_messages(requirements, usecase_diagram)
build_edit_messages(requirements, current_diagram, instruction)
build_repair_messages(requirements, current_diagram, errors)
normalized = normalize_generated_ids("class", generated_class_diagram)
# Validate normalized.diagram with ClassDiagram + lint_class before applying it.
```

All builders return a fresh `list[{"role": ..., "content": ...}]`. JSON context is serialized deterministically; XML-tag
content is escaped; edit and repair always request one full diagram. `PROMPT_VERSION` is independent of schema/dataset versions.

## Canonical modelling policy for prompts

The text between the markers below is the source embedded verbatim in every model prompt. Update policy here, bump
`PROMPT_VERSION`, and refresh prompt snapshots together; do not copy these rules into another template.
The single prompt specification is `ml/prompts/prompt_spec.json`. Every builder appends `/no_think` to the user message;
training, evaluation and inference must use those exact messages rather than independently toggling Qwen3 thinking.

### Generated-ID normalization (outside the IR and prompt contract)

`normalize_generated_ids(diagram_type, diagram)` is a pure, versioned helper for **new diagram generation**. Call it after
strict JSON parsing and forbidden-field checks, and before Pydantic/lint, in both dataset construction and product/evaluation
generation. It only changes malformed `relations[].id` (`r*` for Use Case, `e*` for Class) and `constraints[].id` (`k*`) when
the old ID is a unique alphanumeric/underscore token beginning with a letter and ending in a digit (for example,
`rel_c3_c4` or `con_c1_1`). Valid IDs are never renumbered. A `constraint.target` that names
a renamed relation is updated; an ambiguous target fails closed. Entity IDs, semantic content, names and relation endpoints are
never guessed. Pydantic/lint/PlantUML gates still decide acceptance after normalization.

`ID_NORMALIZER_VERSION = "1.1.0"`; the result contains the full diagram and ordered `IdChange` values with
`as_dict() -> {path,before,after}`. Keep raw
output and normalized output as separate lineage outside IR/training targets. The offline synthetic-data pipeline may also
apply it to a repair response whose parent is a newly generated draft, because those IDs have no external identity yet.
**Do not call it on product edit/repair output for an existing user diagram**: those tasks must preserve existing IDs, and a
malformed ID may represent an attempted change to an existing element.
This adds a public helper, not a schema shape/rule change: `SCHEMA_VERSION` remains `1.2` and the frozen sample fingerprint
remains unchanged. The Web track must use the same helper in its generation apply path; it must not copy this logic.

<!-- PROMPT_POLICY_START -->
- Output names, descriptions and constraint text in English even when requirements are Vietnamese; preserve the original domain meaning.
- Model business/domain concepts only. Do not create UI screens, controllers, repositories, database tables, framework classes or implementation services unless the requirements explicitly make them domain concepts.
- Do not turn every actor into a class mechanically. A human/domain-role actor becomes a class only when the requirements give it persistent domain data or behaviour; an external system/device remains only an actor unless it is also explicitly modelled as a domain object.
- Add attributes, methods, use cases, relations and constraints only when supported by stated requirements. Do not invent speculative helpers, generic getters/setters or CRUD methods. A method must represent behaviour stated in the requirements.
- Exception for conventional identity attributes: an entity the requirements already support may carry an identifier, a display name or title, a basic contact channel of a person or organisation, and a timestamp set exactly once by the event that creates that record (for example `createdAt`, `Submission.submittedAt` or `Certificate.issuedAt`) when they add no other business meaning and contradict no requirement. This exception does not cover timestamps of later lifecycle transitions on an existing record, such as `completedAt`, `cancelledAt` or `shippedAt`. Unsupported lifecycle or status fields, authorization, money, eligibility, security or credential data, persistence policy such as soft deletion, relations, methods, entities, use cases and business rules still need stated support.
- Use English PascalCase classifier names, camelCase attribute/method/parameter names and concise verb-phrase use-case names. Static attributes are UPPER_SNAKE and have a string `defaultValue` stated in the requirements.
- IDs restart inside each diagram and use the schema prefixes. Preserve existing IDs and all unrelated content during edit/repair; allocate a new non-conflicting ID only for a new element.
- Omit optional booleans and null fields; only `isAbstract` is always present. Follow schema field order in output. Never emit layout coordinates.
- Use-case associations go actor → use case. `include` goes base → included; `extend` goes extending → base and has a non-empty condition; generalization goes child → parent and joins the same kind.
- Class inheritance goes child → parent; realization goes class → interface; aggregation/composition goes whole (`from`) → part (`to`) and carries both multiplicities plus a role `label`. Composition has whole-side multiplicity `1` or `0..1`. Dependency is reserved for class → enum when an attribute uses that enum.
- Multiplicities use only `1`, `0..*`, `0..1` or `1..*`. Attribute/parameter/return types follow the documented type grammar.
- A derived attribute has `isDerived: true` and a derivation constraint on its class naming the attribute and when it is computed or recomputed. A value computed only on read is represented by a method with a derivation constraint.
- Constraint categories are only precondition, postcondition, invariant, derivation, uniqueness and authorization. Each constraint has one category, one target and one coherent rule; split clauses that need different categories or targets. Numeric constants and all other gold labels must be derivable from the requirements.
- Deleting an element also removes or updates every dependent relation and constraint so the returned full diagram remains valid. Never change an unrelated element merely to reformat or renumber it.
<!-- PROMPT_POLICY_END -->

## Schema changes v1.1 → v1.2

| Change | Why |
|---|---|
| `Param.isNullable` | Method parameters can now be nullable (`Device.execute(command, value?)`, `Order.rate(stars, comment?)`). |
| `isDerived` semantics redefined (see policy) | Allows recomputed fields and null-before-event fields; enforced by a mandatory `derivation` constraint. |
| `isDerived` + `isNullable` allowed together | e.g. `ParkingTicket.fee`, `Rental.fee`: null until a lifecycle event, then computed once. |
| Type grammar | `type`/`returnType`/param types must be a primitive (`UUID String int long double float decimal boolean Date DateTime`), a class name **present in the diagram**, or `List<T>` of those; `void` only as returnType. Canonical form is exactly this — no `T[]`, `list[T]`, `Optional<T>`. |
| `size` is validated against class count | small ≤ 7, medium 8–14, large ≥ 15. |
| Literal enums for `size`, `style`, `language`, `kind`, `category`, relation types; closed key sets; required keys; container types | Pydantic. |
| `defaultValue` must be a string | `"0.50"`, not `0.5`. |
| Semantic duplicate use-case relations, generalization cycles, blank labels, stray files | New lint/CI checks. |

## Derived-data policy (v1.2, replaces the v1.1 "immutable snapshot" wording)

A value that can be computed from other data is modelled in exactly one of three ways:

1. **Computed on read** → a method with a `derivation` constraint (`isFree()`, `isOccupied()`, `hasActiveMembership()`).
2. **Persisted calculated field** → attribute with `isDerived: true`. Its class must carry a `derivation` constraint that names the attribute and states **when it is (re)computed** — "recomputed whenever X changes" (invoice totals, `Reminder.sendAt`, `usesWeather`) or "computed once at event E and never recomputed" (`QuizAttempt.score`, `ParkingTicket.fee`, `Fare.*`). It may be `isNullable` only when the derivation says it is null before the event.
3. **Externally computed snapshot** → also `isDerived: true`, derivation states the source (`RideRequest.estimatedFare` = map-service estimate at request time).

A plain attribute must not be derivable from other data. Lint enforces (2)/(3) mechanically (`derived-undefined`); (1) and "must not be derivable" remain review items.

## Other policy decisions

- **Gold labels must be derivable from the requirements.** Every numeric constant that appears as a `defaultValue` (0.50/day, 10-minute hold, 15 free minutes, 24 hours, 0.80/km, 0.20/min, 1.00/30 min) now appears verbatim in the requirements text. A generator/teacher prompt must follow the same rule.
- **Role checks happen at association creation** (007): `Course.instructor` / `Enrollment.student` / `ForumPost.author` are preconditions, and `changeRole()` is blocked while the user owns courses or holds an active enrollment (stated in requirements).
- **Payment lifecycles** are explicit: 002 hold/expire + refund; 003 authorize → capture/void; 005 succeeded/failed attempts, invoice paid at most once, close-out only after payment; 009 promo applied to `Payment.amount`, completion via gateway or cash confirmation; 011 `Charge` succeeded/failed with at most one success per rental.
- **Method identity** is `(ownerClassId, name, parameterTypes)` — overloads are allowed, signatures must be unique. Attribute identity is `(ownerClassId, name)`. Member UUIDs are an editor/Yjs concern, not part of the IR. Element/relation/constraint ids (`a*/uc*/c*/r*/e*/k*`) are stable only within a frozen artifact.
- **Test-set rule** (wording fixed): test samples are never used as demonstrations or training examples; their requirements are of course fed to the model under evaluation.
- `Patient ◆ MedicalRecord` composition kept (008): patient deletion is out of scope for that sample.

## Sample-level changes in this round

- **001** `Fine.amount` derived; fine creation rule; `pay()` post; `isPaid ⇔ paidAt`; overdue/status defined both ways; `overdueDays()` formula; `Book.availableCopies()` removed; `DAILY_RATE` in requirements.
- **002** `HOLD_MINUTES=10` + `EXPIRED` status + `expire()`; percentage formula; `Payment.amount = totalAmount`.
- **003** Authorize/capture/void payment model (`PaymentStatus`, `Capture Payment`, `Void Payment` use cases); promotion precondition split and timed; percentage formula; `Payment.amount` invariant; `rate(comment?)`.
- **004** `fee` is derived+nullable with lifecycle; `findFreeSpot` fallback rule; report formulas; `issueTicket()` post.
- **005** creation postcondition PENDING.
- **006** `Device.execute(command, value?)`; `usesWeather` derived.
- **007** role-at-creation model; option index bounds; `AttemptAnswer.isCorrect` has its own derivation.
- **008** `send()` post; reschedule resets `isSent`; `sendAt` recomputation allowed by policy; booking post.
- **009** full transition postconditions; `Start Trip` use case; promo applied via `Payment.applyPromo()` + derivation; rates in requirements; `estimatedFare` as external snapshot.
- **010** `isExpired() = status != FROZEN and today > endDate`; status invariant.
- **011** new small sample (bike rental), placed in `test_seed`.

## Round 4 changes (review of v1.2; schema unchanged, dataset bumped to v1.3)

- **001** `Loan.assessReturn()` creates the Fine; `close()` requires it paid. Flow: assessReturn → pay → close.
- **002** Late-success payment after EXPIRED/CANCELLED is refunded at once; CONFIRMED only if the booking was PENDING when the payment succeeded (also in requirements).
- **003** `rate(stars, comment?)` was already nullable in v1.2 — no change.
- **004** `beginExit()` guarded (`exitTime null and not isClosed`) so `fee` really is computed once.
- **005** `Payment.status` (SUCCEEDED/FAILED), `amount = invoice.total`, at most one SUCCEEDED, `Invoice.isPaid()`; `Stay.close()` requires paid invoice and sets `actualCheckOut`; `addServiceRequest` constraints now target `Stay`.
- **007** `suspend()/unsuspend()/changeRole()` postconditions + "suspended users cannot act"; new Enrollment is ACTIVE; `Course.isPaid() = price > 0`; `Payment.amount` derivation with coupon; `ContentType` enum; `Cancel Enrollment` use case backed by requirements; `grade()` bounded by `maxScore`.
- **008** `complete()` requires `slot.endTime <= now`; `startTime < endTime`.
- **009** `Payment.paidAt` nullable; `completeViaGateway()` / `completeCash()` set it; `applyPromo()` before payment; `RideRequest.TIMEOUT_MINUTES = 5` (in requirements); `goOnline/goOffline/verifyDocument` postconditions.
- **010** `purchaseMembership(plan)` and `bookClass()` creation postconditions; `renew(plan)` uses the chosen plan; membership payment declared out of scope in requirements.
- **011** `Charge` record (SUCCEEDED/FAILED) with uniqueness; `Station.dockBike/undockBike` (restocking); `Rider.rentBike()` creation rule; unique serial numbers; `dockCount > 0`; `returnToService()` guard.

## Round 5 changes (dataset v1.4 — final review before freeze)

- **011** Bike state machine closed: `BikeStatus` gains `IN_TRANSIT`; invariant is now "AVAILABLE/MAINTENANCE ⇔ docked at exactly one station, RENTED/IN_TRANSIT ⇔ docked nowhere". `undockBike()` (AVAILABLE → IN_TRANSIT) and `dockBike()` (IN_TRANSIT → AVAILABLE) are the restock pair; MAINTENANCE bikes are repaired in place and never undocked (stated in requirements). `Rider.rentBike()` and `Rental.end(station, damaged)` are single atomic transactions; `Bike.markDamaged()` replaced by `Rental.damageReported` + the `damaged` argument of `end()`. New secondary actor `Card Processor` → `Charge Rental Fee`; new use case `Return Bike to Service`.
- **007** `publish()` / `isPublished` backed by requirements + `Publish Course` use case; enrollment and catalog require a published course.

## Round 7 changes (dataset v1.6, 2026-09-30)

Only the three few-shot samples changed; the eight `test_seed` samples are byte-identical. The modelling policy now
allows conventional identity attributes only (identifier, display name/title, basic contact channel, record-creation
timestamp), so every other attribute of a few-shot sample is stated in its requirements; defects that both
calibration reviewers found are fixed in the IR.

- **001** Requirements state the member data kept (name, email, joining date) as a fact rather than a new goal, each
  title's publication year, when a late fee was paid, and that past loans of a removed copy stay in the history.
  `Loan → BookCopy` becomes `0..1` so a kept loan can outlive its removed copy. The "return flow" invariant (a call
  order, not a state condition) is removed; `close()` now requires a paid Fine by state instead of "assessReturn() has
  run". The stated 14-day period is a static `Loan.LOAN_PERIOD_DAYS` with a class postcondition, like
  `Fine.DAILY_RATE`.
- **003** Requirements state sign-in with email/password plus name and phone. The default delivery address, the
  business license, the vehicle plate and availability, and the restaurant address and open flag are stated as
  account/restaurant data (no new user story, so no stated goal lacks a use case); so are the gateway reference,
  pickup/delivery times and the promotion expiry date. `PaymentStatus` drops `FAILED`, which no requirement supports,
  and `Payment.gatewayRef` is required (the Payment exists only once the gateway authorized it). `Order → Payment`
  becomes `0..1` (a promotion is applied before the Payment exists). Derivations added for `calculateTotal()`,
  `OrderItem.subtotal()` and `Promotion.isValid()`.
- **007** Requirements state the password, soft deletion with its time, course description and price, module order,
  lesson duration, quiz passing score, coupon expiry, certificate verification code and the payment's gateway
  reference. The publish postcondition and the instructor-only authorization are split into two constraints.
  `Lesson.durationMinutes` is required (stated), and `Coupon.isValid()` gets its derivation (as `Promotion.isValid()`).

## Round 8 changes (dataset v1.7, 2026-09-30)

Only few-shot **007** changed; every other sample, including all eight `test_seed` samples, is byte-identical to
v1.6. Class constraint `k8` no longer mixes a catalog-query rule with an enrollment rule on `Course`: it is now a
single creation precondition on `Enrollment` requiring `course.isPublished = true`. Catalog visibility remains in
the Use Case Diagram. This aligns the frozen golden with the one-category/one-target constraint policy.

## Round 6 changes (dataset v1.5)

- **005** Double-booking closed: `Reservation.overlaps(from, to)` on the half-open interval `[checkInDate, checkOutDate)`, `checkInDate < checkOutDate`, uniqueness "two non-CANCELLED reservations of the same room never overlap", `findAvailableRooms()` derivation and `from < to` (also stated in requirements).
- **002** `Ticket.price` is derived: `= showtime.basePrice` at booking creation, never recomputed (stated in requirements; no seat/dynamic pricing).
- **011** Requirements now list all four bike statuses (available, rented, under maintenance, in transit) — the state machine is closed on both sides.
- **008** Reminder when booked/rescheduled under 24 h: sent immediately — `sendAt = max(now, startTime - 24 h)` (stated in requirements).
- **001** `removeCopy()` guarded: only copies not on loan can be removed; past loans kept as history (stated in requirements).
- Added `requirements.txt` so the CI gates can be run without guessing dependencies.

## Freeze record (2026-09-16; re-frozen 2026-09-30 as `samples-v1.7`)

- The complete 11-sample gallery passed manual visual review.
- `freeze_manifest.json` locks every canonical sample plus `samples.jsonl` and `split_manifest.json` using normalized SHA-256 hashes.
- Dataset fingerprint: `6cc01df2975c5cd56109ba055f635a08a65c43192ad78c81435406032e6dbae1` (`samples-v1.7`; v1.6 was `0fe786e044fce0ba5624084f2e1fbeebb4b4846a0df5c763f45dc2fa9df83523`).
- Any change to requirements, Use Case/Class semantic content, a canonical sample, or the split requires a new dataset version and a newly reviewed freeze manifest. Formatting, tooling, documentation or regenerated visualization changes may keep the version only when `freeze_dataset.py --check` remains green.
- To freeze a deliberately bumped release: run `python3 generate.py --write --force-frozen`, then `python3 freeze_dataset.py --write --frozen-on YYYY-MM-DD --force`; changed content is rejected unless `datasetVersion` was bumped. Review the resulting fingerprint before committing/tagging it.

## Post-freeze work

The Vietnamese-input batch remains outside this English golden seed. PlantUML/SVG generation, render validation, semantic display and manual visual acceptance were completed for `samples-v1.5`; the v1.7 gallery was regenerated and renders cleanly.

## Sizes

| id | domain | style | UC | classes | constraints |
|---|---|---|---|---|---|
| 001 | library | prose | 6 | 6 | 15 |
| 002 | cinema | bullet | 10 | 13 | 13 |
| 003 | food delivery | user stories | 13 | 14 | 14 |
| 004 | parking lot | prose | 5 | 9 | 14 |
| 005 | hotel | prose | 11 | 13 | 24 |
| 006 | smart home | bullet | 8 | 12 | 8 |
| 007 | e-learning | prose | 16 | 18 | 40 |
| 008 | hospital | user stories | 10 | 12 | 14 |
| 009 | ride hailing | bullet | 17 | 18 | 27 |
| 010 | gym | prose | 8 | 8 | 20 |
| 011 | bike rental | prose | 7 | 7 | 22 |

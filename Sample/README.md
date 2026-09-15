# UML samples — schema v1.1

10 samples (English requirements → Use Case JSON + Class JSON), revised after the v1.0 audit (2026-09-15).
All 10 pass the v1.1 linter (structural rules only — see "What the linter does not prove"), and 29 negative mutation tests
confirm the linter rejects every loophole listed in the audit.

## Files and workflow

| File | Role |
|---|---|
| `generate_and_lint.py` | **Source of truth.** Sample definitions + linter. Writes JSON/JSONL only when the whole batch is clean; exit code non-zero otherwise. All I/O is UTF-8. Output dir defaults to the script's own directory; override with `--output-dir`. |
| `test_lint.py` | Negative fixtures (29 mutations). Must exit 0 in CI. |
| `sample_001..010.json`, `samples.jsonl` | Generated canonical artifacts. Do not hand-edit — edit the Python and regenerate. |
| `split_manifest.json` | Machine-readable split. Pipelines must read this, never `samples.jsonl` as a whole. |

```bash
python3 generate_and_lint.py            # regenerate (py generate_and_lint.py on Windows)
python3 generate_and_lint.py --check    # CI: lint + fail on drift between code and canonical files, writes nothing
python3 test_lint.py                    # CI: negative tests
```

## Schema changes v1.0 → v1.1

| Change | Reason |
|---|---|
| `isOptional` **renamed** `isNullable` | Defined as "value may be null"; the attribute is always present on the object. |
| `isDerived: true` on attributes | Persisted, immutable calculated snapshot (invoice totals, quiz score, ticket count). A derived attribute must have a `derivation` constraint and cannot be nullable. |
| `defaultValue` (string) **required** on static attributes | `FREE_MINUTES = "15"`, `HOURS_BEFORE = "24"`, `DAILY_RATE = "0.50"`, … |
| `constraints[].category` | One of `precondition`, `postcondition`, `invariant`, `derivation`, `uniqueness`, `authorization`. |
| Enum `dependency` enforced **both ways** | Every enum attribute needs a dependency edge and vice-versa. |
| Name uniqueness is case-insensitive | `User` and `user` clash. |
| Closed key sets, ID formats, metadata enums, naming conventions, boolean types, semantic multiplicity, method signature uniqueness | See linter list below. |

## Sample-level decisions (resolves audit §3)

- **001** `close()` guards on `isOverdue()` (time-based), not on the stored status; `BookCopy.isAvailable` is now a method; `Member.canBorrow()` removed; `Manage Catalog` description matches the three stated operations.
- **002** `Refund Payment` now **extends** `Cancel Booking` [succeeded payment exists]; at most one `SUCCEEDED` payment per booking; cancel allowed for PENDING/CONFIRMED.
- **003** Added `Cancel Order` (requirements updated), `Mark Order Preparing`, `MenuItem.update()`; removed `enable()`; full status-transition constraints on `Order` and `Delivery`; 1–5 stars added to requirements.
- **004** Exit sequence defined (`beginExit()` → fee → pay if `fee > 0` → `close()` → barrier); free-parking formula fixed (grace threshold, whole duration charged); `Pay Parking Fee` now **extends** `Exit` [fee > 0]; compact/large declared at entry (requirements updated); `isOccupied` is a method.
- **005** `Confirm Reservation` use case added; cancellable = PENDING or CONFIRMED-without-Stay; `Make Reservation include Search Rooms` kept and stated in requirements; `ServiceRequest → InvoiceLine` is `0..1 — 1`; invoice totals are `isDerived` snapshots; room-charge lines defined.
- **006** `Execute Rule Actions` **extends** `Evaluate Automation Rule` [enabled and condition true] and **includes** `Control Device`; Smart Device linked to `Control Device` and `Report Energy Reading`; `RuleAction → Device` is an association; `DeviceCommand` enum replaces free-text commands.
- **007** Actor `Registered User` removed (no behaviour was truly shared); Student/Instructor linked directly; ACTIVE-enrollment rule on Take Quiz, Submit Assignment, QuizAttempt, Submission; passing the final quiz → `Enrollment.complete()` → Certificate; `User.delete()` + `deletedAt` (soft delete) with ADMIN authorization; `grade()` → `calculateScore()`; score/isCorrect are `isDerived` snapshots.
- **008** `Appointment → TimeSlot` is `0..* — 1` + uniqueness on active appointments (cancelled ones keep the link as history); Reminder is `1` and created at booking (requirements updated); `Department ◇ Doctor` is `1 — 0..*`; `Patient ◆ MedicalRecord` composition kept as a deliberate decision — patient deletion is out of scope for this sample.
- **009** `RideRequest.cancel()` only while PENDING; `Trip.cancel()` only while ACCEPTED; `Driver.acceptRequest()` is the atomic step; `Rider → PaymentMethod` dependency added; CASH resolved by two extensions of `Pay Fare` (`Process Gateway Payment` [card/wallet], `Confirm Cash Payment` [cash]); comment is optional in requirements; rating requires COMPLETED.
- **010** `freeze()/unfreeze()` kept **and** backed by requirements + use cases (Front Desk Staff); `frozenAt` added; renew postcondition; `capacity > 0`; `checkIn()` failure semantics stated.

## Class-diagram policy (v1.1)

1. Domain model, not design model — no service/controller/repository classes.
2. An actor becomes a class only if the system stores data about it or links it to other objects.
3. A behaviour becomes a method only if the requirements state it, on the object whose state it changes.
4. Nullable lifecycle fields use `isNullable: true`.
5. An attribute typed as another class is modelled as an association (`Driver.currentLocation: Location` is the one value-object exception).
6. Every enum attribute has a `dependency` edge (enforced both ways).
7. **Derived data policy (replaces the absolute rule):** a derived value is either a method (`isFree()`, `isOccupied()`, `isAvailable()`) or an attribute marked `isDerived: true`, which means a persisted immutable snapshot explained by a `derivation` constraint. Plain attributes must not be derivable.
8. Rules the graph cannot express go to `constraints[]` with a `category` and a `target` (element or relation id), worded to be checkable.

## Constraint scoring (decided for the evaluation harness)

A predicted constraint matches a gold constraint when `target` maps to the same matched element (via the entity alignment used for class/actor F1) **and** `category` is equal **and** text similarity ≥ threshold (embedding cosine ≥ 0.80, fallback LLM-judge "same rule: yes/no"). Report constraint P/R/F1 separately from structural F1; never fold it into the class/relation numbers.

## Identity

- IDs `a*/uc*/c*/r*/e*/k*` are stable **within a frozen artifact** only; they are assigned by position when a sample is regenerated. The editor/Yjs runtime must mint UUID/ULIDs once per node, edge and constraint and keep them; class members (attributes, methods, params) are identified by name within their class (uniqueness enforced) — member-level UUIDs are an editor concern, not part of the semantic IR.
- Vietnamese-input fixtures are still intentionally excluded from this batch.

## What the linter checks (v1.1)

Sample: closed key set, schemaVersion, id format, `size`/`style`/`language` enums, non-empty requirements.
Use case: closed key sets; id formats; unique actor/use-case ids and names (case-insensitive); actor kind; non-empty description; unique relation ids; closed relation types; no self-relation; association only actor↔use case; include/extend only use case↔use case; extend requires `condition`, other types forbid it; generalization same kind; no multiplicities; every use case reachable from an actor; constraints: unique id, category enum, non-empty text, existing target.
Class: closed key sets; id formats; unique ids and names (case-insensitive); PascalCase classes, camelCase attributes/methods/params, UPPER_SNAKE_CASE static attributes and literals; kind enum; booleans really boolean; enum = literals only, unique literals, never abstract, never in association/aggregation/composition/inheritance; interface = no attributes + abstract; visibility enum; non-empty types; unique attribute names; unique method signatures (name + param types); unique param names; static ⇒ `defaultValue`, non-static ⇒ no `defaultValue`; derived ⇒ not nullable; unique relation ids; closed relation types; no self-relation; multiplicity presence per type, format and lower ≤ upper; composition whole side `1`/`0..1`; realization class → interface; inheritance class→class or interface→interface; no inheritance cycles; enum dependency ⇔ enum attribute; duplicate edges need distinct labels; constraints as above.

## What the linter does not prove

Business direction and meaning of include/extend, whole/part choice, whether a method is really required, and whether the model reflects the requirements. Those need human review (the audit process) — `lint() == []` is necessary, not sufficient.

## Sizes

| id | domain | style | UC | classes | constraints |
|---|---|---|---|---|---|
| 001 | library | prose | 6 | 6 | 9 |
| 002 | cinema | bullet | 10 | 13 | 9 |
| 003 | food delivery | user stories | 11 | 13 | 10 |
| 004 | parking lot | prose | 5 | 9 | 10 |
| 005 | hotel | prose | 11 | 12 | 11 |
| 006 | smart home | bullet | 8 | 12 | 8 |
| 007 | e-learning | prose | 14 | 17 | 21 |
| 008 | hospital | user stories | 10 | 12 | 11 |
| 009 | ride hailing | bullet | 16 | 18 | 17 |
| 010 | gym | prose | 8 | 8 | 15 |

`size` is assigned by class count (small ≤ 7, medium 8–14, large ≥ 15).

# UML samples — schema v1.2 (dataset `samples-v1.5`)

11 English samples (requirements → Use Case JSON + Class JSON): the 10 revised after the v1.1 audit (2026-09-15)
plus `sample_011`, a new **small** held-out sample so the test seed covers every size.

Status: candidate golden seed — all findings from rounds 1–6 addressed (see "Round 4", "Round 5", "Round 6"). Not yet a frozen golden set — see
"Not covered here" and freeze only after the acceptance checklist in the audit passes on your side (gallery, PlantUML render).

## Files

| File | Role |
|---|---|
| `models.py` | **Executable schema.** Pydantic v2 models, `extra="forbid"`, strict types, ID/name/type/multiplicity formats. |
| `lint.py` | `lint(sample_dict) -> [{code, path, message}]`. Runs the Pydantic parse first (errors come back with code `schema` and a path), then the cross-field UML/policy rules. Never raises. |
| `samples_src.py` | **Source of truth** for the samples. Edit here, then regenerate. |
| `generate.py` | Lints; writes `sample_*.json` + `samples.jsonl` only when the whole batch is clean; `--check` compares with canonical files and flags stray `sample_*.json`; exit code non-zero on any problem; UTF-8; output dir = script dir or `--output-dir`. |
| `test_samples.py` | pytest: 11 positive fixtures from the canonical JSON, JSONL match, drift (`--check`), manifest, trailing-whitespace scan, 43 negative mutations each asserting the expected **error code and path**. |
| `split_manifest.json` | Machine-readable split; validated by `test_manifest`. |
| `requirements.txt` | `pydantic>=2`, `pytest>=7`. |

```bash
cd <this folder>
python3 generate.py                       # Windows: py generate.py
python3 generate.py --check               # CI gate 1
python3 -m pytest test_samples.py -q      # CI gate 2  (or: python3 test_samples.py)
```
Both gates exit non-zero on failure. Install dependencies first: `python3 -m pip install -r requirements.txt` (Windows: `py -m pip install -r requirements.txt`).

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

## Round 6 changes (dataset v1.5)

- **005** Double-booking closed: `Reservation.overlaps(from, to)` on the half-open interval `[checkInDate, checkOutDate)`, `checkInDate < checkOutDate`, uniqueness "two non-CANCELLED reservations of the same room never overlap", `findAvailableRooms()` derivation and `from < to` (also stated in requirements).
- **002** `Ticket.price` is derived: `= showtime.basePrice` at booking creation, never recomputed (stated in requirements; no seat/dynamic pricing).
- **011** Requirements now list all four bike statuses (available, rented, under maintenance, in transit) — the state machine is closed on both sides.
- **008** Reminder when booked/rescheduled under 24 h: sent immediately — `sendAt = max(now, startTime - 24 h)` (stated in requirements).
- **001** `removeCopy()` guarded: only copies not on loan can be removed; past loans kept as history (stated in requirements).
- Added `requirements.txt` so the CI gates can be run without guessing dependencies.

## Not covered here (your side)

Gallery/PlantUML/SVG regeneration and PlantUML render validation; visualizer support for constraints, nullable/derived/default and debug ids; Vietnamese-input batch. The audit's acceptance checklist items for those remain open.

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

# Worker lessons: how to write a sample that passes review first time

These lessons come from 206 defects that both reviewers confirmed in the first 70 generated samples. Only 10% of
those samples passed without a fix round. Almost every defect had one cause: **the requirements and the diagrams did
not say the same thing.** You write both, so you can make them match.

## Round 2: the defects that still remained (fix these first)

After the first lessons, 58% of samples passed first time. The 32 defects that remained were almost all these:

1. **Registration without a use case (10 of 14 missing goals).** If your requirements say that anyone registers,
   signs up, joins, or creates an account or profile ("customers register with their name, email and phone"), that
   is a goal: add *Register <Role>* for **every** role that registers (buyer *and* vendor, student *and*
   instructor). Do the same for "manages <X>" (*Manage <X>*), "browses / searches <X>" (*Browse / Search <X>*).
   Read every requirements sentence once more just for these verbs before you finish.
2. **An association nobody stated (6).** An actor performing an action does not mean an entity stores a link to
   it: "a receptionist confirms an appointment" does **not** give Appointment an association to Receptionist. Add an
   association only when the requirements say one thing belongs to, contains, is assigned to or references another.
   When one entity needs two different links to the same class (departure and arrival airport), add two
   associations with role labels.
3. **A transition method for a merely listed state (3).** Listing `SETTLED` or `CONFIRMED` among the states does not
   state who reaches it or how. Add `settle()` / `confirm()` only after the requirements say who does it ("the agent
   confirms a pending booking, which sets it CONFIRMED"); otherwise leave the state out too.
4. **Money and totals nobody stated (4).** No `totalAmount`, `unitPrice`, `discountPercent` or coverage amount unless
   the requirements state that value for that entity. "A valid code reduces the price" does not say how; write the
   rule ("by a percentage") into the requirements before adding `discountPercent`.
5. **Extra states and rules (4).** Still no `FAILED` / `COMPLETED` that the requirements do not list, and no extra
   eligibility rule ("account must be ACTIVE to deposit") the requirements do not state.
6. **Mandatory multiplicity for something created later (2).** "A licence is issued only after payment" means the
   order has `0..1` licence, not `1`.

## Method (follow it for every job)

1. **Write the requirements first**, within the word range of the job.
2. **Make an inventory from your own requirements text** (keep it in your head; do not write it to a file):
   - every actor named;
   - every goal an actor has: each sentence of the form "<actor> can / wants to / does <verb> ..." is one goal;
   - every entity, every attribute each entity is said to have, and for each status field the exact states named.
3. **Draw both diagrams only from the inventory.** Every inventory item appears in a diagram, and every diagram
   element traces back to a phrase in the requirements.
4. **If the diagram needs something the requirements do not say, add one sentence to the requirements first** and
   stay within the word range. Otherwise leave it out of the diagram.
5. **Before finishing, check both directions**: requirements → diagram (nothing missing) and diagram →
   requirements (nothing invented).

## The defects reviewers find most often

**1. A stated goal has no use case (63 of 206).** Every goal sentence needs its own use case with an association
from the actor who pursues it. Goals that were missed most often:
- registering or creating a profile, account, store or course ("the customer registers ..." → *Register Customer*);
- cancelling, withdrawing or rejecting ("approves or rejects" → the reject outcome needs a use case too, or one
  *Review* use case whose description covers both outcomes);
- viewing, searching, reviewing or tracking something the requirements mention;
- a goal of a secondary role (lab technician, interviewer, game master): model that actor and its goal, do not give
  the goal to another actor.

**2. An invented element (62).** Do not add anything the requirements do not state:
- **enum literals**: if the requirements list the states `PENDING, APPROVED, REJECTED`, the enum has exactly
  those. Never add the "usual" extra states (`CANCELLED`, `CLOSED`, `REFUNDED`, `EXPIRED`, `COMPLETED`, `LOCKED`,
  `VOID`, `RESOLVED`, ...);
- **actors**: no *System Admin*, *Alarm System* or other actor unless the requirements name that role;
- **classes**: no *Branch*, *StaffMember*, *Transaction*, *PackageType* unless the requirements name that concept
  and give it data or behaviour;
- **methods**: one method per stated behaviour only; no `updateStatus`, `updateProfile`, `release`, `refund`,
  `approve`, `abort` unless that behaviour is stated;
- **rules**: no eligibility rule, threshold or limit that is not stated (no "credit score >= 650", no "account in
  good standing", no "enough leave days").

**3. An invented business attribute (33).** Identity attributes are free: an id, a name or title, a contact
channel (email, phone), and the timestamp set when the record is created. Everything else must be stated:
- no `status` field unless the requirements name its states;
- no money, fee, limit, rate, overdraft or discount cap unless stated;
- no credential or security data (card expiry, ID-card number, password) unless stated;
- no timestamp of a later change (`updatedAt`, `shippedAt`, `paidAt` on a record created earlier, `completedAt`)
  unless stated;
- no availability or eligibility flag (`isAvailable`, `isResolved`, `isPaid`) unless stated.

**4. A constraint the diagram cannot check or that bends a rule (17 + 8).**
- Copy the stated condition exactly: "cancel only while PENDING" is `status = PENDING`, not "before dispatch".
- A constraint may only use attributes and relations that exist in the Class Diagram. If it needs the players who
  joined a lobby, the lobby must have that association.
- The use-case and class constraints for the same rule must say the same thing.

**5. include / extend used wrongly (12).**
- `include`: a step that always happens inside the base use case.
- `extend`: an optional or exceptional step of the *same* actor inside the base use case, with a condition. A
  step that happens only sometimes ("a prescription is created when necessary", "payment only for paid courses")
  is an extend, not an include.
- A *separate later goal* (cancel a submitted request, approve an application, end a session, dispatch a
  shipment) is never an extend: give it its own use case and actor association.

**6. A stated entity or state is missing from the Class Diagram (8).** If the requirements apply a coupon, the
Class Diagram has a Coupon; if they name a pickup state, the enum has it.

## Worked example (from a confirmed defect)

Requirements: "An order is CREATED, then PAID, then SHIPPED. A customer can cancel an order while it is CREATED."

- Wrong: `OrderStatus {CREATED, PAID, SHIPPED, CANCELLED, REFUNDED}`, no *Cancel Order* use case.
- Right: *Cancel Order* use case associated with Customer; `Order.cancel()` with precondition `status = CREATED`.
  Cancelling must leave the order in some state, so write that state into the requirements ("... cancel an order
  while it is CREATED, which sets it to CANCELLED") and only then add `CANCELLED`. Never add `REFUNDED`.

## Approved example

`context/example-<size>.json` (when present) is an approved sample from another domain. It shows the expected level
of detail: only stated elements, every stated goal modelled. Learn the discipline, never copy its scenario, names
or wording.

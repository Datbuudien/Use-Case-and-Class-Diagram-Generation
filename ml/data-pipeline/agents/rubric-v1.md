# Synthetic UML review rubric v1

Version: `1.3.0`

Score every rubric item from 1 to 5, where 5 means no problem. A score below 4 must be backed by at least one
major or critical issue with that rubric code. Every issue cites exactly one clause ID below (for example `R2.1`)
and lists its `targets`: the element IDs it is about, written `usecase:<id>` or `class:<id>`, or `requirements` /
`seed` when no diagram element applies. Use only IDs that exist in the packet.

## Purpose

The question is only: **would a model trained on this sample learn a wrong model?** Do not hunt for flaws. No
sample is perfect; a sample that is as good as the approved golden samples is accepted. Report a major issue only
when you are confident a careful reviewer would refuse to train on the sample because of it.

## Clauses

Clauses marked *(minor only)* can never be major or critical.

- `R1.1` Every actor and user goal stated in the requirements is modelled.
- `R1.2` Every entity and every lifecycle state stated in the requirements is modelled. A stated rule that is
  modelled only partly, only in the other diagram, or only in prose is *minor*.
- `R2.1` No class, actor, use case, relation, method or enum literal is invented without support in the
  requirements or the modelling policy.
- `R2.2` No attribute adds unsupported business meaning: lifecycle or status, authorization, money, eligibility,
  security or credential data, persistence policy such as soft deletion, or a timestamp for a later transition of
  an existing record.
- `R2.3` *(minor only)* Conventional identity attributes of a supported entity (identifier, display name or title,
  basic contact channel, or a timestamp set once by the event that creates that record, such as `submittedAt` or
  `issuedAt`) are allowed by the modelling policy.
- `R3.1` *(minor only)* Use-case granularity: a use case that is a UI step, a system-internal step, or a merge of
  two goals.
- `R3.2` include, extend and generalization have the correct meaning and direction.
- `R4.1` Relation kind and direction do not contradict the requirements (for example composition where the part
  is stated to outlive or move between wholes, inheritance between unrelated concepts, an inverted relation).
  Choosing aggregation, composition or association when the requirements do not state ownership is *minor*.
- `R4.2` Multiplicities do not contradict an explicitly stated rule. A multiplicity where the requirements are
  silent or only imply an order of creation is *minor*.
- `R4.3` *(minor only)* abstract, interface and enum choices.
- `R5.1` *(minor only)* Constraint form: category, target, or several rules in one constraint.
- `R5.2` A constraint or derivation states something the requirements contradict, or depends on data no element
  holds (for example a value derived from an unspecified external source).
- `R5.3` *(minor only)* A derived attribute or computed method without a derivation constraint.
- `R6.1` *(minor only)* The Class Diagram has no operation for a step a use case describes.
- `R6.2` The two diagrams contradict each other or the modelling policy.
- `R7.1` *(minor only)* Naming and canonical form not enforced by lint.
- `R8.1` Domain, size range, style and language match the seed.

## Severity

- `critical`: the sample cannot be repaired into a correct training example without new requirements or a new seed:
  incoherent or self-contradictory requirements (`requirements` target), a sample that does not match its seed
  (`R8.1`), or diagrams that model a different system (`R1.x` or `R6.x` on a diagram).
- `major`: only one of these, under a clause not marked *(minor only)*:
  - **missing**: a stated actor, user goal, entity or lifecycle state is absent (`R1.1`, `R1.2`);
  - **invented**: an element or attribute with no support (`R2.1`, `R2.2`);
  - **contradiction**: an element contradicts the requirements, the other diagram or the policy (`R3.2`, `R4.1`,
    `R4.2`, `R5.2`, `R6.2`).
  Invention is repairable: it is `major`, never `critical`, however often it repeats.
- `minor`: everything else, including every clause marked *(minor only)*, a defensible choice between two valid
  options, or a rule that could be formalised more completely. Minor issues never block acceptance.

**Golden anchor.** The approved golden samples define what is acceptable. A choice, pattern or level of detail that
the golden samples also show (`golden-conventions.json`, IDs `GC01`...) is never a major issue. Golden samples are
fixed reference data: never judge them, only judge against them.

## Decision

- `accept`: no critical or major issue.
- `fix`: at least one major issue and no critical issue.
- `reject`: at least one critical issue, with `rejectReason` naming it. Use `rejectReason: none` for accept and fix.

Each reject reason needs a matching critical issue: `seed_mismatch` a critical `R8` issue; `incoherent_requirements`
a critical issue whose diagram is `requirements`; `unusable_sample` a critical `R1` or `R6` issue on the `usecase` or
`class` diagram.

The pipeline decides from the issues, not from the `decision` label. A verdict is invalid, retried once and then
recorded as a judge error when a score below 4 has no major or critical issue with the same rubric code; a critical
issue has `rejectReason: none`; a reject reason has no matching critical issue; `rejectReason` is not `none` without
a critical issue; a clause does not exist or does not belong to the issue's rubric code; or a target is not an ID in
the packet. A major or critical issue that cites a clause marked *(minor only)* is recorded as minor, and a score
below 4 that loses its backing that way is recorded as 4.

Two reviewers review independently. A blocking issue counts only when both reviewers hold it: an issue raised by
one reviewer alone is sent once to the other reviewer to confirm or refute with evidence. After the first review
the list of issues to fix is frozen; later rounds check that those issues were resolved and look only for
regressions inside the changed elements.

For every issue report its severity, rubric code, clause, diagram, targets, element description, the problem, and
one concrete fix. Report at most 5 major issues, the most important first. Do not rewrite either diagram.

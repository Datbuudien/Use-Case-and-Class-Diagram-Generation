# Synthetic UML review rubric v1

Version: `1.0.0`

Score every rubric item from 1 to 5, where 5 means no problem.

- R1 requirement coverage: every actor, goal, and business rule in the requirements is modelled in the appropriate diagram.
- R2 no invention: every modelled concept is supported by the requirements or the modelling policy.
- R3 use-case modelling: actors are external roles; use cases are user goals; include, extend, and generalization have the correct meaning and direction.
- R4 class modelling: relation kind and direction, stated multiplicities, and abstract/interface/enum choices are correct.
- R5 constraints: each constraint has the correct category, is checkable, targets the correct element, and every derived attribute has a derivation.
- R6 cross-diagram consistency and policy: the Class Diagram supports every use case and neither diagram contradicts the other or the modelling policy.
- R7 naming and canonical form: naming and canonical-form details not enforced by lint are correct.
- R8 seed fit: domain, size range, style, and language match the seed.

Decision rules:

- `accept`: no critical or major issue and every score is at least 4.
- `fix`: every problem is repairable without replacing the requirements or changing the seed.
- `reject`: the requirements are incoherent, the sample does not match the seed, or invention is systematic.

For every issue report its severity, rubric code, diagram, element id or requirements location, the problem, and one concrete fix. Do not rewrite either diagram.

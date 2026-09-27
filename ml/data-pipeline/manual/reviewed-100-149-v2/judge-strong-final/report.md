# Judge v1 report

- Source candidates: 50
- Selected for this judge tier: 1
- Judged: 33
- Accepted: 32
- Rejected: 1
- Failed structured responses: 0
- Provider attempts/errors: 103/70
- Blocker: all candidates failed for role judge
- Decision rule: accept iff criticalIssues is empty and every score is >= 4
- Model counts: {"gemini-3.5-flash":11,"gemini-3.6-flash":8,"gemini-3.7-flash":6,"gemini-3.8-flash":8}
- Average scores: {"datasetUsefulness":4.97,"internalConsistency":4.909,"requirementsCoverage":4.939,"semanticCorrectness":4.909,"umlQuality":4.939}
- Critical issue codes: {"class_semantics":2}

Rejected samples

- sample_116: The abstract class 'Transaction' has a mandatory association 'sourceAccount' (e16) with multiplicity '1'. This is semantically incorrect for 'CashDepositTransaction', which does not have an internal source account.; The abstract class 'Transaction' has a mandatory association 'destinationAccount' (e17) with multiplicity '1'. This is semantically incorrect for 'WithdrawalTransaction' (which has no destination account) and 'WireTransferTransaction' (which transfers to an external bank rather than an internal Account).

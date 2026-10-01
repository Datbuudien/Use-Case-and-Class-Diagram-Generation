# Smoke `w42c_smoke_r120` — clean-control audit (2026-09-30)

Rubric 1.2.0, `agent-assets-v1.4`, two keys. Gate FAIL: round-1 recall codex 0.83 / claude 1.00, final recall 0.83,
**final clean acceptance 0/10** (threshold 0.80). Below: every issue held by two keys on a clean control, labelled
by an ai-delegated audit. `both` = both judges raised it; `X+Y-confirm` = raised by X, confirmed by Y.

Labels: F = fixed since (samples-v1.6 amendment); G = genuine defect the control audit missed; Q1 = only a
mixed or misfiled constraint category; Q2 = event-named timestamp; D = debatable.

| Control | Held | Clause | Label | Issue |
|---|---|---|---|---|
| sample_001 | both | R1.1 | F | The requirements state that members register with their name and email, but the use-case diagram has no member-registration use case. |
| sample_003 | both | R1.1 | F | The use-case diagram omits stated goals for saving a default delivery address, registering a driver's vehicle plate and availability, registering or … |
| sample_003 | both | R2.2 | F | FAILED adds an unsupported payment lifecycle state; the requirements state only authorization, capture, and voiding and do not define payment failure. |
| sample_007 | both | R2.2 | Q2 | These event timestamps and the payment gateway reference add business or integration data not stated in the requirements; the policy permits only a generic … |
| sample_007 | codex+claude-confirm | R1.2 | F | The requirements state that lessons have a duration, but durationMinutes is nullable, allowing lessons without one. |
| sample_007 | codex+claude-confirm | R5.3 | F | isValid() is a computed-on-read method, but Coupon has no derivation constraint defining its result; the Payment precondition merely uses the method. |
| sample_114 | both | R1.2 | G | The requirement limits transfers to accounts belonging to the Customer, but the ownership and transaction associations do not require the source and … |
| sample_114 | both | R3.1 | G | Audit Account Status Change represents internal logging rather than an external actor's user goal; the required logging is already expressible as a … |
| sample_114 | both | R4.1 | G | Composition asserts that AuditLog records are lifecycle-owned and deleted with Account, but the requirements only require the status change to be logged and … |
| sample_114 | codex+claude-confirm | R5.1 | Q1 | k1 categorizes both CustomerID uniqueness and the credit-score eligibility rule as uniqueness, while k6 categorizes both TellerID authorization and … |
| sample_114 | codex+claude-confirm | R5.1 | G | k4 and k5 target the actor classes although they govern Account operations, k8 targets Transaction although it specifies the effects of Account.transfer and … |
| sample_114 | codex+claude-confirm | R6.1 | G | The class model states the PendingVerification-to-Active postcondition but exposes no Account behavior for the teller-driven verification and activation … |
| sample_109 | both | R1.2 | G | The Customer has an email attribute, but no constraint or other element models the requirement that the email address be verified. |
| sample_109 | both | R5.1 | G | The transfer amount limit is checked before a transfer and is therefore a precondition, not a class invariant. |
| sample_109 | codex+claude-confirm | R1.2 | G | The diagram models legal-hold and fraud outcomes but does not state that successful validation creates an Account in the Active state. |
| sample_109 | codex+claude-confirm | R4.2 | D | The mandatory one-to-one multiplicities assert that every Account has exactly one CreditLimit, which is not stated by the requirements. |
| sample_109 | codex+claude-confirm | R5.1 | Q1 | k7 is targeted at Transaction even though it specifies the outcomes and atomic balance updates of Account.transferFunds, and it combines distinct transfer … |
| sample_109 | codex+claude-confirm | R5.1 | Q1 | An authorization constraint also contains denial postconditions about preserving the limit and logging the decision, mixing constraint categories. |
| sample_109 | claude+codex-confirm | R6.1 | G | In uc3 the BankManager approves or denies a limit increase. CreditLimit only offers requestIncrease, so the class diagram has no operation for the stated … |
| sample_111 | both | R2.1 | G | This undifferentiated account-to-transaction association adds a third account role beyond the supported sourceAccount and destinationAccount associations. … |
| sample_111 | codex+claude-confirm | R3.1 | G | These are system-internal validation and logging steps rather than goals pursued by external actors. |
| sample_111 | codex+claude-confirm | R5.1 | G | The constraint is categorized as an invariant even though both clauses describe event-triggered results of account opening and rejected frozen-account … |
| sample_136 | both | R2.1 | G | This generic status-update method permits arbitrary DeliveryTask status changes. The requirements state the specific accept and complete transitions, while … |
| sample_136 | both | R5.1 | Q1 | The uniqueness constraint combines unique trackingNumber with positive-weight and valid-destination rules. The latter conditions are invariants or creation … |
| sample_136 | codex+claude-confirm | R5.1 | Q1 | The uniqueness constraint also contains destination-validity and positive-weight conditions. Those are creation validation conditions, not uniqueness … |
| sample_138 | both | R4.2 | G | The DriverProfile-end multiplicity is 1, requiring every Route to have a Driver even before the Assign Route use case occurs. Route assignment must be … |
| sample_138 | both | R5.3 | G | canCarry computes a Boolean result from the supplied weight and maximumCapacity, but it has no derivation constraint defining that result. |
| sample_138 | codex+claude-confirm | R1.2 | G | The stated transition rule permits only In Transit to Delivered or Failed, but updateStatus accepts every TaskStatus and no constraint restricts the current … |
| sample_138 | codex+claude-confirm | R5.1 | Q1 | k1 places destination validity under a uniqueness constraint, while k7 places the Failed-status failure-reason prerequisite together with a delivery … |
| sample_139 | codex+claude-confirm | R1.2 | G | Invoice generation is modelled as a postcondition of downloading the Invoice, whereas the requirement says the Invoice is generated automatically once every … |
| sample_139 | codex+claude-confirm | R2.2 | G | The requirements state that a Driver can be Available before assignment but never define an ASSIGNED status or a transition to it. The ASSIGNED enum literal … |
| sample_139 | codex+claude-confirm | R5.1 | Q1 | The constraint categorised as uniqueness also contains the unrelated invariant that Package weight is positive. |
| sample_139 | codex+claude-confirm | R5.1 | Q1 | Both constraints combine rules from different categories: k1 mixes identifier uniqueness with minimum containment, and k2 mixes tracking-number uniqueness … |
| sample_139 | claude+codex-confirm | R4.2 | G | Each Shipment must have exactly one Route. The requirements say the Dispatcher creates the Shipment first and assigns it to a Route later, so a newly … |
| sample_139 | claude+codex-confirm | R4.2 | G | Every Package must have at least one DeliveryTask. Packages exist inside a Shipment before any Route or DeliveryTask is assigned, and the requirements never … |
| sample_139 | claude+codex-confirm | R5.1 | G | The postcondition says the system generates the Invoice as a result of Download Invoice. The requirements say the Invoice is generated automatically when … |
| sample_147 | both | R2.2 | Q2 | The requirements say that completed repairs must be logged but never require recording the repair-completion time. completedAt therefore adds an unsupported … |
| sample_147 | codex+claude-confirm | R4.1 | D | Both relations use composition, although the requirements only say that Sensors are associated with Devices and that Alerts link to Sensors. No … |
| sample_147 | codex+claude-confirm | R5.1 | Q1 | These constraints combine predicates from different categories: k2 mixes AlertID uniqueness with relationship cardinality, k5 mixes Threshold uniqueness … |
| sample_147 | codex+claude-confirm | R5.1 | Q1 | The uniqueness constraint also asserts that the Threshold value is positive; positivity is a validation precondition or invariant, not a uniqueness condition. |
| sample_147 | codex+claude-confirm | R6.1 | G | The class diagram contains Sensor, Threshold, and Alert structure but no method or class constraint stating that exceeding a Threshold automatically … |
| sample_147 | claude+codex-confirm | R1.2 | G | The requirements say an Alert is generated automatically when a Sensor reading exceeds a predefined Threshold. The class diagram does not model this … |
| sample_147 | claude+codex-confirm | R4.2 | G | The part-side multiplicity is '1', so every Sensor must always have a Threshold. The requirements only say a Threshold is unique to a SensorID (at most one … |

Totals: fixed (golden v1.6 amendment) 5, genuine control defect 24, policy Q1: mixed constraint category 10, policy Q2: event-named timestamp 2, debatable 2 (of 43).

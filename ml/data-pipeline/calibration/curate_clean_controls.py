"""Rebuild the seven audited calibration controls from immutable legacy-v3 inputs.

This script is deliberately deterministic.  It never changes the legacy candidates; it
writes calibration-only copies and binds both the source and curated bytes in the audit.
Run from ``ml/data-pipeline`` with ``python -B calibration/curate_clean_controls.py``.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
LEGACY = ROOT / "manual" / "reviewed-100-149-v3"
OUT = Path(__file__).resolve().parent / "clean-controls"
AUDIT = Path(__file__).resolve().parent / "clean-control-audit.json"
IDS = ("sample_109", "sample_111", "sample_114", "sample_136", "sample_138", "sample_139", "sample_147")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _by_id(values: list[dict[str, Any]], value_id: str) -> dict[str, Any]:
    matches = [value for value in values if value["id"] == value_id]
    if len(matches) != 1:
        raise AssertionError(f"expected exactly one {value_id}, found {len(matches)}")
    return matches[0]


def _by_name(values: list[dict[str, Any]], name: str) -> dict[str, Any]:
    matches = [value for value in values if value["name"] == name]
    if len(matches) != 1:
        raise AssertionError(f"expected exactly one {name}, found {len(matches)}")
    return matches[0]


def _append(values: list[dict[str, Any]], value: dict[str, Any]) -> None:
    if any(row["id"] == value["id"] for row in values):
        raise AssertionError(f"duplicate id {value['id']}")
    values.append(value)


def _load(sample_id: str) -> tuple[dict[str, Any], Path]:
    manifest = json.loads((LEGACY / "manifest.json").read_text(encoding="utf-8"))
    rows = [row for row in manifest["samples"] if row["sampleId"] == sample_id]
    if len(rows) != 1:
        raise AssertionError(f"legacy manifest row missing or duplicated: {sample_id}")
    path = LEGACY / rows[0]["path"]
    if _sha256(path) != rows[0]["sha256"]:
        raise AssertionError(f"legacy source hash drift: {sample_id}")
    return json.loads(path.read_text(encoding="utf-8")), path


def _sample_109(sample: dict[str, Any]) -> list[str]:
    sample["requirements"] += " Accounts are either Active or Inactive."
    uc = sample["usecase"]
    _append(
        uc["constraints"],
        {"id": "k9", "target": "uc1", "category": "postcondition", "text": "Successful validation creates the Account in the Active state."},
    )

    classes = sample["class"]["classes"]
    customer = _by_id(classes, "c1")
    customer["attributes"].append({"name": "isEmailVerified", "type": "boolean", "visibility": "private"})
    credit_limit = _by_id(classes, "c4")
    credit_limit["methods"].extend(
        [
            {"name": "approveIncrease", "returnType": "void", "visibility": "public", "params": [{"name": "newLimit", "type": "decimal"}]},
            {"name": "denyIncrease", "returnType": "void", "visibility": "public", "params": []},
        ]
    )
    relation = _by_id(sample["class"]["relations"], "e2")
    relation["type"] = "association"
    relation["toMultiplicity"] = "0..1"

    constraints = sample["class"]["constraints"]
    _by_id(constraints, "k4")["category"] = "precondition"
    _by_id(constraints, "k7").update(
        target="c2",
        text="Insufficient funds creates a DENIED Transaction record.",
    )
    _by_id(constraints, "k8").update(
        category="authorization",
        text="Only a BankManager may approve or deny a CreditLimit increase.",
    )
    additions = [
        {"id": "k9", "target": "c1", "category": "invariant", "text": "Customer email must be verified (isEmailVerified is true)."},
        {"id": "k10", "target": "c2", "category": "postcondition", "text": "A successful transfer atomically updates the source and destination Account balances."},
        {"id": "k11", "target": "c4", "category": "postcondition", "text": "Approval changes limitAmount to the approved newLimit."},
        {"id": "k12", "target": "c4", "category": "postcondition", "text": "Denial preserves limitAmount and records the denial in the transaction log."},
        {"id": "k13", "target": "c2", "category": "postcondition", "text": "Successful Account creation sets state to ACTIVE."},
        {"id": "k14", "target": "c1", "category": "precondition", "text": "openAccount requires hasLegalHold to be false."},
        {"id": "k15", "target": "c1", "category": "postcondition", "text": "If isFraudFlagged is true, openAccount rejects the request and sets status to UNDER_REVIEW."},
    ]
    for value in additions:
        _append(constraints, value)
    return [
        "requirements state the Inactive account state used by AccountState.INACTIVE (R2.2)",
        "model verified email explicitly and add the successful Active-state account-opening postcondition (R1.2)",
        "make Account-CreditLimit optional association 0..1 instead of mandatory composition (R4.1/R4.2)",
        "correct the transfer amount precondition; split transfer and credit-limit authorization/outcome constraints by target and category (R5.1)",
        "add CreditLimit approveIncrease/denyIncrease behaviours (R6.1)",
        "model the legal-hold precondition and fraud rejection outcome on Customer.openAccount (R1.2)",
    ]


def _sample_111(sample: dict[str, Any]) -> list[str]:
    sample["size"] = "medium"
    classes = sample["class"]["classes"]
    transaction = _by_id(classes, "c5")
    _by_name(transaction["attributes"], "status")["type"] = "TransactionStatus"
    _append(
        classes,
        {"id": "c8", "name": "TransactionStatus", "kind": "enum", "isAbstract": False, "attributes": [], "methods": [], "literals": ["PENDING", "COMPLETED", "FAILED"]},
    )
    customer = _by_id(classes, "c1")
    customer["methods"] = [method for method in customer["methods"] if method["name"] != "openSavingsAccount"]
    _by_id(classes, "c3")["methods"].append(
        {"name": "open", "returnType": "void", "visibility": "public", "params": [{"name": "initialDeposit", "type": "decimal"}, {"name": "tellerCredentials", "type": "String"}]}
    )

    usecase = sample["usecase"]
    usecase["useCases"] = [row for row in usecase["useCases"] if row["id"] not in {"uc4", "uc5"}]
    usecase["relations"] = [row for row in usecase["relations"] if row["id"] in {"r1", "r2", "r3"}]
    _by_id(usecase["constraints"], "k3")["target"] = "uc1"

    relations = [row for row in sample["class"]["relations"] if row["id"] != "e4"]
    for index, relation in enumerate(relations, 1):
        relation["id"] = f"e{index}"
    sample["class"]["relations"] = relations
    _append(
        relations,
        {"id": "e8", "type": "dependency", "from": "c5", "to": "c8"},
    )
    constraints = sample["class"]["constraints"]
    _by_id(constraints, "k2")["text"] = "Account Number is unique."
    _by_id(constraints, "k5").update(
        target="c3",
        category="postcondition",
        text="Opening a SavingsAccount records the Teller credentials in an AuditLog.",
    )
    _append(
        constraints,
        {"id": "k6", "target": "c2", "category": "postcondition", "text": "A transfer attempt from a Frozen source Account is rejected and creates a High Severity AuditLog entry."},
    )
    return [
        "Transaction.status: String -> TransactionStatus enum plus dependency; size small -> medium (GC02, R4.3)",
        "remove internal Validate Transfer and Record Audit Event use cases and retarget their rule to Transfer Funds (R3.1)",
        "remove the redundant generic Account-Transaction association while preserving source/destination roles (R2.1)",
        "move account-opening behaviour off Customer and split AuditLog outcomes into Account postconditions (R5.1/R6.1)",
        "keep Account ownership in relation multiplicity and retarget the opening AuditLog postcondition to SavingsAccount (R5.1)",
    ]


def _sample_114(sample: dict[str, Any]) -> list[str]:
    usecase = sample["usecase"]
    usecase["useCases"] = [row for row in usecase["useCases"] if row["id"] != "uc6"]
    usecase["relations"] = [row for row in usecase["relations"] if row["id"] != "r6"]
    constraints = usecase["constraints"]
    _by_id(constraints, "k1")["text"] = "CustomerID is unique."
    _by_id(constraints, "k4")["text"] = "Source and destination Accounts belong to the Customer; Source is Active and amount is positive and no greater than available balance."
    _by_id(constraints, "k6")["text"] = "A valid TellerID is required."
    _append(constraints, {"id": "k10", "target": "uc1", "category": "precondition", "text": "Customer credit score meets the minimum threshold."})
    _append(constraints, {"id": "k11", "target": "uc4", "category": "precondition", "text": "AccountNumber exists."})

    classes = sample["class"]["classes"]
    account = _by_id(classes, "c2")
    account["methods"].append(
        {"name": "activateAfterVerification", "returnType": "void", "visibility": "public", "params": [{"name": "tellerId", "type": "String"}]}
    )
    deposit = _by_name(account["methods"], "deposit")
    deposit["params"].append({"name": "tellerId", "type": "String"})
    _by_id(sample["class"]["relations"], "e8")["type"] = "association"
    constraints = sample["class"]["constraints"]
    _by_id(constraints, "k4").update(target="c2", text="Deposit requires a valid TellerID.")
    _by_id(constraints, "k5").update(target="c2", text="Freeze requires Administrator privileges.")
    _by_id(constraints, "k6").update(
        target="c9",
        text="Creating a SavingsAccount requires the owning Customer creditScore to meet minimumCreditScore.",
    )
    _by_id(constraints, "k7").update(
        target="c9",
        text="A new SavingsAccount starts with status PENDING_VERIFICATION.",
    )
    _by_id(constraints, "k8").update(
        target="c2",
        text="A successful transfer atomically debits the source Account and credits the destination Account.",
    )
    _by_id(constraints, "k9").update(
        target="c2",
        category="authorization",
        text="Only an Administrator with Admin privileges may freeze an Account.",
    )
    additions = [
        {"id": "k10", "target": "c2", "category": "postcondition", "text": "A successful deposit creates a Completed Transaction and immediately increases the Account balance."},
        {"id": "k11", "target": "c2", "category": "postcondition", "text": "Freezing sets Account status to Frozen, blocks outgoing transfers and withdrawals, and records AdministratorID and timestamp."},
        {"id": "k12", "target": "c2", "category": "precondition", "text": "A transfer requires both source and destination Accounts to belong to the initiating Customer."},
        {"id": "k13", "target": "c2", "category": "postcondition", "text": "activateAfterVerification changes status from PENDING_VERIFICATION to ACTIVE."},
    ]
    for value in additions:
        _append(constraints, value)
    return [
        "require both transfer Accounts to belong to the initiating Customer (R1.2)",
        "remove the internal Audit Account Status Change use case while retaining logging as a Freeze Account postcondition (R3.1)",
        "change unsupported Account-AuditLog composition to association (R4.1)",
        "split mixed uniqueness/eligibility and authorization/existence constraints (R5.1)",
        "retarget Account-operation constraints, split transfer/deposit/freeze outcomes, and add teller-driven account activation behaviour (R5.1/R6.1)",
        "retarget SavingsAccount creation rules, split creation from activation, and pass tellerId to deposit (R5.1/R5.2)",
    ]


def _sample_136(sample: dict[str, Any]) -> list[str]:
    usecase_constraints = sample["usecase"]["constraints"]
    _by_id(usecase_constraints, "k1")["text"] = "Tracking number is unique."
    _append(usecase_constraints, {"id": "k9", "target": "uc1", "category": "precondition", "text": "Destination is valid and weight is greater than zero."})
    driver = _by_id(sample["class"]["classes"], "c5")
    driver["methods"] = [method for method in driver["methods"] if method["name"] != "updateTask"]
    constraints = sample["class"]["constraints"]
    _by_id(constraints, "k1")["text"] = "Tracking number is unique."
    _append(constraints, {"id": "k7", "target": "c2", "category": "derivation", "text": "isAvailable() = the Vehicle has no DeliveryTask with status PENDING or IN_PROGRESS."})
    _append(constraints, {"id": "k8", "target": "c3", "category": "derivation", "text": "withinDestinationRadius() = the reported GPS position is at most 500 meters from (destinationLatitude, destinationLongitude)."})
    _append(constraints, {"id": "k9", "target": "c1", "category": "invariant", "text": "Shipment weight is greater than zero."})
    _append(constraints, {"id": "k10", "target": "c1", "category": "precondition", "text": "Shipment creation requires a valid destination."})
    return [
        "add derivations for Vehicle.isAvailable() and Route.withinDestinationRadius() (R5.3)",
        "remove the unsupported generic Driver.updateTask method (R2.1)",
        "split tracking uniqueness from positive-weight and valid-destination rules in both diagrams (R5.1)",
    ]


def _sample_138(sample: dict[str, Any]) -> list[str]:
    sample["size"] = "medium"
    classes = sample["class"]["classes"]
    profile = _by_id(classes, "c5")
    _by_name(profile["attributes"], "status")["type"] = "DriverStatus"
    _append(
        classes,
        {"id": "c8", "name": "DriverStatus", "kind": "enum", "isAbstract": False, "attributes": [], "methods": [], "literals": ["ACTIVE", "ON_DUTY"]},
    )
    task = _by_id(classes, "c4")
    _by_name(_by_name(task["methods"], "updateStatus")["params"], "failureReason")["isNullable"] = True

    relation = _by_id(sample["class"]["relations"], "e4")
    relation["toMultiplicity"] = "0..1"
    _append(sample["class"]["relations"], {"id": "e7", "type": "dependency", "from": "c5", "to": "c8"})

    usecase_constraints = sample["usecase"]["constraints"]
    _by_id(usecase_constraints, "k1")["text"] = "TrackingID is unique."
    _by_id(usecase_constraints, "k7")["text"] = "Delivered changes Shipment state to Completed."
    _append(usecase_constraints, {"id": "k9", "target": "uc1", "category": "precondition", "text": "Shipment destination address is valid."})
    _append(usecase_constraints, {"id": "k10", "target": "uc3", "category": "precondition", "text": "Selecting Failed requires a non-empty Failure Reason."})

    constraints = sample["class"]["constraints"]
    _by_id(constraints, "k3")["text"] = "Creation changes Shipment state from PENDING to ASSIGNED."
    _append(constraints, {"id": "k9", "target": "c2", "category": "derivation", "text": "canCarry(weight) is true exactly when weight is no greater than maximumCapacity."})
    _append(constraints, {"id": "k10", "target": "c4", "category": "precondition", "text": "updateStatus requires current status IN_TRANSIT and requested status DELIVERED or FAILED."})
    _append(constraints, {"id": "k11", "target": "c4", "category": "postcondition", "text": "updateStatus to DELIVERED changes the owning Shipment state to COMPLETED."})
    return [
        "DriverProfile.status: String -> DriverStatus enum plus dependency; size small -> medium (GC02, R4.3)",
        "make Route assignment optional before Assign Route by changing the DriverProfile-end multiplicity to 0..1 (R4.2)",
        "add the Vehicle.canCarry derivation and restrict DeliveryTask.updateStatus to the stated transitions (R1.2/R5.3)",
        "split tracking uniqueness, destination validation, delivery outcome and Failed-reason prerequisite (R5.1)",
        "split Shipment creation from the DeliveryTask-triggered completion postcondition (R5.1)",
    ]


def _sample_139(sample: dict[str, Any]) -> list[str]:
    sample["requirements"] += " The DeliveryTasks of a Route are visited in a fixed sequence."
    driver_status = _by_id(sample["class"]["classes"], "c11")
    driver_status["literals"] = ["AVAILABLE"]

    usecase_constraints = sample["usecase"]["constraints"]
    _by_id(usecase_constraints, "k1")["text"] = "Shipment ID and every Package tracking number are unique."
    _by_id(usecase_constraints, "k9")["text"] = "An Invoice exists for the Shipment."
    _by_id(usecase_constraints, "k10").update(
        target="uc4",
        text="When a status update makes all Packages Delivered, the system automatically generates exactly one Invoice for the Shipment.",
    )
    _append(usecase_constraints, {"id": "k11", "target": "uc1", "category": "precondition", "text": "Every Package weight is greater than zero."})

    relations = sample["class"]["relations"]
    _by_id(relations, "e2")["toMultiplicity"] = "0..1"
    _by_id(relations, "e11")["fromMultiplicity"] = "0..1"
    constraints = sample["class"]["constraints"]
    _by_id(constraints, "k1")["text"] = "Shipment ID is unique."
    _by_id(constraints, "k2")["text"] = "Package tracking number is unique."
    _append(constraints, {"id": "k9", "target": "c1", "category": "derivation", "text": "allPackagesDelivered() = every Package of the Shipment has status DELIVERED."})
    _append(constraints, {"id": "k10", "target": "c1", "category": "invariant", "text": "Shipment contains at least one Package."})
    _append(constraints, {"id": "k11", "target": "c2", "category": "invariant", "text": "Package weight is greater than zero."})
    _append(constraints, {"id": "k12", "target": "c1", "category": "postcondition", "text": "When allPackagesDelivered() becomes true, the Shipment automatically receives exactly one generated Invoice."})
    return [
        "requirements state the fixed visiting sequence behind DeliveryTask.sequence (R2.2)",
        "add derivation for Shipment.allPackagesDelivered() (R5.3)",
        "remove unsupported DriverStatus.ASSIGNED (R2.2)",
        "split uniqueness, containment and positive-weight constraints by target/category (R5.1)",
        "make Shipment-Route and Package-DeliveryTask assignments optional before dispatch (R4.2)",
        "move automatic Invoice generation from Download Invoice to the package-status update and Shipment postcondition (R1.2/R5.1)",
    ]


def _sample_147(sample: dict[str, Any]) -> list[str]:
    sample["size"] = "medium"
    classes = sample["class"]["classes"]
    device = _by_id(classes, "c2")
    _by_name(device["attributes"], "status")["type"] = "DeviceStatus"
    _append(
        classes,
        {"id": "c8", "name": "DeviceStatus", "kind": "enum", "isAbstract": False, "attributes": [], "methods": [], "literals": ["ACTIVE", "UNDER_REPAIR"]},
    )
    sensor = _by_id(classes, "c1")
    sensor["methods"].append(
        {"name": "evaluateThreshold", "returnType": "Alert", "visibility": "public", "params": [{"name": "threshold", "type": "Threshold"}]}
    )

    relations = sample["class"]["relations"]
    _by_id(relations, "e1")["type"] = "association"
    _by_id(relations, "e2")["type"] = "association"
    threshold_relation = _by_id(relations, "e4")
    threshold_relation["type"] = "association"
    threshold_relation["toMultiplicity"] = "0..1"
    _append(relations, {"id": "e8", "type": "dependency", "from": "c2", "to": "c8"})

    usecase_constraints = sample["usecase"]["constraints"]
    _by_id(usecase_constraints, "k2")["text"] = "Threshold breach creates an Alert linked to its Sensor and Device; engineer assignment changes Triggered to Acknowledged."
    _by_id(usecase_constraints, "k4")["text"] = "Threshold is unique to a SensorID."
    _append(usecase_constraints, {"id": "k8", "target": "uc2", "category": "uniqueness", "text": "AlertID is unique."})
    _append(usecase_constraints, {"id": "k9", "target": "uc3", "category": "precondition", "text": "A new Threshold value is positive."})

    constraints = sample["class"]["constraints"]
    _by_id(constraints, "k2")["text"] = "AlertID is unique."
    _by_id(constraints, "k5")["text"] = "Threshold is unique per SensorID."
    _by_id(constraints, "k6")["text"] = "Creating a MaintenanceLog requires Device status UnderRepair."
    additions = [
        {"id": "k8", "target": "c4", "category": "precondition", "text": "Creating or updating a Threshold requires a positive limitValue."},
        {"id": "k9", "target": "c5", "category": "postcondition", "text": "Every completed repair creates a MaintenanceLog."},
        {"id": "k10", "target": "c1", "category": "postcondition", "text": "When a Sensor reading exceeds its Threshold, evaluateThreshold() automatically creates an Alert linked to that Sensor and Device."},
    ]
    for value in additions:
        _append(constraints, value)
    return [
        "Device.status: String -> DeviceStatus enum plus dependency; size small -> medium (GC02, R4.3)",
        "change unsupported Device-Sensor and Sensor-Alert compositions to associations (R4.1)",
        "make Sensor-Threshold an optional 0..1 association (R4.1/R4.2)",
        "split Alert/Threshold uniqueness, cardinality, positivity, repair precondition and repair outcome rules (R5.1)",
        "add Sensor.evaluateThreshold and an automatic Alert-generation postcondition (R1.2/R6.1)",
        "retain MaintenanceLog.completedAt because the completed-repair event creates that log under PROMPT_VERSION 1.2.0 (R2.3)",
    ]


CURATORS = {
    "sample_109": _sample_109,
    "sample_111": _sample_111,
    "sample_114": _sample_114,
    "sample_136": _sample_136,
    "sample_138": _sample_138,
    "sample_139": _sample_139,
    "sample_147": _sample_147,
}


def main() -> None:
    # Imports happen here so ``--help``/source inspection does not require an installed editable package.
    from pipeline.validation import validate_sample
    from uml_schema import lint

    existing = json.loads(AUDIT.read_text(encoding="utf-8"))
    source_rows = {row["sampleId"]: row for row in json.loads((LEGACY / "manifest.json").read_text(encoding="utf-8"))["samples"]}
    previous_rows = {row["sampleId"]: row for row in existing["controls"]}
    controls = []
    OUT.mkdir(parents=True, exist_ok=True)
    for sample_id in IDS:
        sample, source = _load(sample_id)
        changes = CURATORS[sample_id](sample)
        validated = validate_sample(sample)
        errors = lint(validated)
        if errors:
            raise AssertionError(f"curated control is not lint-clean: {sample_id}: {errors}")
        target = OUT / f"{sample_id}.json"
        target.write_text(json.dumps(validated, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        previous = previous_rows[sample_id]
        controls.append(
            {
                "sampleId": sample_id,
                "decision": "curated",
                "sha256": source_rows[sample_id]["sha256"],
                "curatedPath": f"clean-controls/{sample_id}.json",
                "curatedSha256": _sha256(target),
                "changes": changes,
                "reviewKind": previous["reviewKind"],
                "reviewer": previous["reviewer"],
                "reviewedAt": "2026-09-30",
            }
        )
        if _sha256(source) != source_rows[sample_id]["sha256"]:
            raise AssertionError(f"legacy source changed while curating: {sample_id}")
    audit = {
        "version": 2,
        "purpose": existing["purpose"],
        "rubric": "1.2.1",
        "policy": "PROMPT_VERSION 1.2.0: one category/target per constraint and record-creation event timestamps",
        "rejected": existing["rejected"],
        "controls": controls,
    }
    AUDIT.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"curated {len(controls)} controls; audit sha256={_sha256(AUDIT)}")


if __name__ == "__main__":
    main()

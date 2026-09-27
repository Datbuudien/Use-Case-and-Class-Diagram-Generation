"""Build candidate-v3 from immutable candidate-v2 after the 2026-09-27 independent AI review.

Only samples with a material finding are changed; every other file is copied byte-for-byte so its
hash, and therefore its judge evidence, stays valid. Requirements stay byte-identical, every repair
is recorded outside the IR, and each repaired sample must pass schema, lint and full-sample gates
while it is built. The v2 directory is never modified.
"""

from __future__ import annotations

import argparse
import copy
import importlib.util
import json
import os
import sys
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[4]
PACKAGE = ROOT / "ml" / "data-pipeline"
SOURCE = PACKAGE / "manual" / "reviewed-100-149-v2"
OUTPUT = Path(__file__).resolve().parent
sys.path.insert(0, str(PACKAGE))

from pipeline.judging import load_candidates  # noqa: E402
from pipeline.validation import parse_diagram, validate_sample  # noqa: E402

_spec = importlib.util.spec_from_file_location("repair_reviewed_v2", SOURCE / "repair_reviewed_v2.py")
assert _spec is not None and _spec.loader is not None
v2 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(v2)

DATASET_VERSION = "candidate-v3"
REPAIR_POLICY_VERSION = "1.1.0"
PRODUCER = "independent-ai-review-repair-v3"
REVIEWER = "independent-ai-review"

stable = v2.stable
class_by_name = v2.class_by_name


def attr(name: str, type_: str, **extra: Any) -> dict[str, Any]:
    return v2.attr(name, type_, **extra)


def constant(name: str, type_: str, value: str) -> dict[str, Any]:
    return {"name": name, "type": type_, "visibility": "public", "isStatic": True, "defaultValue": value}


def relation_between(sample: dict[str, Any], from_name: str, to_name: str, label: str) -> dict[str, Any]:
    source = class_by_name(sample, from_name)["id"]
    target = class_by_name(sample, to_name)["id"]
    matches = [
        item
        for item in sample["class"]["relations"]
        if item["from"] == source and item["to"] == target and item.get("label") == label
    ]
    if len(matches) != 1:
        raise ValueError(f"{sample['id']}: expected one relation {from_name}->{to_name} {label!r}")
    return matches[0]


def constraint(sample: dict[str, Any], diagram: str, fragment: str) -> dict[str, Any]:
    matches = [item for item in sample[diagram]["constraints"] if fragment in item["text"]]
    if len(matches) != 1:
        raise ValueError(f"{sample['id']}: expected one {diagram} constraint containing {fragment!r}")
    return matches[0]


def drop_actor_association(sample: dict[str, Any], actor: str, usecase: str) -> None:
    actor_id = v2.actor_by_name(sample, actor)["id"]
    usecase_id = v2.usecase_by_name(sample, usecase)["id"]
    before = len(sample["usecase"]["relations"])
    v2.remove_usecase_relations(
        sample,
        lambda item: item["type"] == "association" and item["from"] == actor_id and item["to"] == usecase_id,
    )
    if len(sample["usecase"]["relations"]) != before - 1:
        raise ValueError(f"{sample['id']}: association {actor}->{usecase} not found")


def repair_100(sample: dict[str, Any], notes: list[str]) -> None:
    v2.add_usecase_relation(sample, "include", "Place Order", "Process Payment")
    notes.append("usecase.relations: Place Order now includes Process Payment (was reachable only from the secondary gateway)")


def repair_102(sample: dict[str, Any], notes: list[str]) -> None:
    relation_between(sample, "ShoppingCart", "LineItem", "items")["fromMultiplicity"] = "0..1"
    relation_between(sample, "Order", "LineItem", "purchasedItems")["fromMultiplicity"] = "0..1"
    notes.append("class.relations: LineItem whole-side multiplicities 1 -> 0..1 to match 'cart or order, never both'")


def repair_109(sample: dict[str, Any], notes: list[str]) -> None:
    v2.ensure_attr(class_by_name(sample, "Customer"), attr("hasLegalHold", "boolean"))
    v2.ensure_attr(class_by_name(sample, "Account"), attr("overdraftLimit", "decimal"))
    for class_name, attribute in (("Account", "balance"), ("Transaction", "amount"), ("CreditLimit", "limitAmount")):
        v2.get_attr(class_by_name(sample, class_name), attribute)["type"] = "decimal"
    for item in class_by_name(sample, "CreditLimit")["methods"]:
        for parameter in item["params"]:
            if parameter["type"] == "double":
                parameter["type"] = "decimal"
    constraint(sample, "class", "customerId must be unique")["category"] = "uniqueness"
    constraint(sample, "class", "accountNumber must be unique")["category"] = "uniqueness"
    constraint(sample, "class", "must not exceed balance plus overdraft")["text"] = (
        "transferFunds amount must not exceed balance plus overdraftLimit."
    )
    notes.append("class: modelled Customer.hasLegalHold and Account.overdraftLimit used by stated rules")
    notes.append("class: money attributes/parameters double -> decimal; uniqueness rules use the uniqueness category")


def repair_116(sample: dict[str, Any], notes: list[str]) -> None:
    relation_between(sample, "Transaction", "Account", "sourceAccount")["toMultiplicity"] = "0..1"
    relation_between(sample, "Transaction", "Account", "destinationAccount")["toMultiplicity"] = "0..1"
    v2.remove_attr(class_by_name(sample, "InternalTransferTransaction"), "destinationAccountNumber")
    v2.ensure_method(
        class_by_name(sample, "BankTeller"),
        v2.method(
            "processWireTransfer",
            "WireTransferTransaction",
            [v2.param("source", "Account"), v2.param("externalBankName", "String"), v2.param("amount", "decimal")],
        ),
    )
    v2.add_constraint(
        sample,
        "Transaction",
        "invariant",
        "An internal transfer references source and destination Accounts; a cash deposit references only its "
        "destination; a withdrawal or wire transfer references only its source Account.",
    )
    notes.append("class.relations: Transaction source/destination Account 1 -> 0..1 (strong-judge rejection)")
    notes.append("class: removed duplicate destinationAccountNumber; processWireTransfer takes source, bank and amount")


def repair_117(sample: dict[str, Any], notes: list[str]) -> None:
    relation_between(sample, "Transaction", "Account", "destinationAccount")["toMultiplicity"] = "0..1"
    v2.add_constraint(
        sample,
        "Transaction",
        "invariant",
        "An internal transfer references a destination Account; cash and ATM withdrawals have none.",
    )
    v2.remove_attr(class_by_name(sample, "SavingsAccount"), "minimumInitialBalance")
    v2.ensure_attr(class_by_name(sample, "AccountApplication"), constant("MINIMUM_INITIAL_DEPOSIT", "decimal", "50.00"))
    v2.ensure_attr(class_by_name(sample, "WithdrawalAuthorization"), constant("HIGH_VALUE_THRESHOLD", "decimal", "5000.00"))
    notes.append("class.relations: Transaction destinationAccount 1 -> 0..1 for cash/ATM withdrawals")
    notes.append("class: stated 50.00 and 5000.00 limits are static constants on the classes that apply them")


def repair_119(sample: dict[str, Any], notes: list[str]) -> None:
    v2.remove_actor(sample, "Patient")
    notes.append("usecase.actors: removed Patient actor that had no use case (requirements give it no action)")


def _replace_text(sample: dict[str, Any], diagram: str, fragment: str, text: str) -> None:
    constraint(sample, diagram, fragment)["text"] = text


def repair_121(sample: dict[str, Any], notes: list[str]) -> None:
    _replace_text(sample, "usecase", "must each be unique", "National Insurance Number must be unique and the contact email must be valid.")
    notes.append("usecase.constraints: removed invented email uniqueness (requirement says valid email)")


def repair_124(sample: dict[str, Any], notes: list[str]) -> None:
    _replace_text(sample, "usecase", "must each be unique", "National Health ID must be unique and the email address must be verified.")
    notes.append("usecase.constraints: removed invented email uniqueness (requirement says verified email)")


def repair_125(sample: dict[str, Any], notes: list[str]) -> None:
    _replace_text(sample, "usecase", "identify a unique Patient", "National Insurance number uniquely identifies a Patient.")
    _replace_text(sample, "class", "identify a unique Patient", "National Insurance number must be unique.")
    notes.append("constraints: uniqueness key is the National Insurance number alone, as stated")


def repair_126(sample: dict[str, Any], notes: list[str]) -> None:
    drop_actor_association(sample, "Patient", "Handle Late Cancellation")
    v2.add_usecase_relation(
        sample,
        "extend",
        "Handle Late Cancellation",
        "Cancel Appointment",
        condition="cancellation is within 24 hours of the scheduled time",
    )
    v2.remove_attr(class_by_name(sample, "Doctor"), "specialty")
    v2.remove_attr(class_by_name(sample, "Receptionist"), "deskNumber")
    v2.remove_attr(class_by_name(sample, "Administrator"), "adminLevel")
    _replace_text(sample, "usecase", "must each be unique", "Email must be unique and the NHS number must be exactly ten digits.")
    _replace_text(sample, "class", "Email and NHS number are unique", "Email is unique and the NHS number matches ten digits.")
    notes.append("usecase.relations: late cancellation extends Cancel Appointment instead of a Patient goal")
    notes.append("class: removed invented specialty/deskNumber/adminLevel; constraints no longer invent NHS uniqueness")


def _move_tuition(sample: dict[str, Any], fragment: str, text: str) -> None:
    v2.remove_attr(class_by_name(sample, "Enrollment"), "outstandingTuition")
    v2.ensure_attr(class_by_name(sample, "User"), attr("outstandingTuitionBalance", "decimal"))
    _replace_text(sample, "class", fragment, text)


def repair_128(sample: dict[str, Any], notes: list[str]) -> None:
    _move_tuition(sample, "Outstanding tuition must be zero", "Student outstandingTuitionBalance must be zero and the Course active.")
    notes.append("class: tuition balance moved from Enrollment to User; it is checked before an Enrollment exists")


def repair_131(sample: dict[str, Any], notes: list[str]) -> None:
    _move_tuition(sample, "No outstanding tuition and Course capacity", "Student outstandingTuitionBalance is zero and Course capacity is available.")
    notes.append("class: tuition balance moved from Enrollment to User; it is checked before an Enrollment exists")


def repair_133(sample: dict[str, Any], notes: list[str]) -> None:
    drop_actor_association(sample, "Student", "Notify Payment Failure")
    v2.add_usecase_relation(sample, "extend", "Notify Payment Failure", "Enroll in Course", condition="payment is declined")
    v2.remove_usecase(sample, "Generate Module Quiz")
    v2.add_usecase_relation(sample, "include", "Enroll in Course", "Process Payment Transaction")
    quiz = v2.usecase_by_name(sample, "Complete Quiz")
    sample["usecase"]["constraints"].append(
        {
            "id": v2.next_id(sample["usecase"]["constraints"], "k"),
            "target": quiz["id"],
            "category": "precondition",
            "text": "The system generates the Module Quiz once the Module content is completed.",
        }
    )
    v2.remove_attr(class_by_name(sample, "Course"), "completionPercentage")
    notes.append("usecase: payment failure extends enrollment; system quiz generation is a Complete Quiz precondition")
    notes.append("usecase.relations: Enroll in Course includes Process Payment Transaction")
    notes.append("class: removed per-student completionPercentage from shared Course (Enrollment.progress holds it)")


def repair_134(sample: dict[str, Any], notes: list[str]) -> None:
    v2.add_usecase_relation(sample, "include", "Enroll in Course", "Verify Enrollment Payment")
    v2.add_class(
        sample,
        "QuizAttempt",
        attributes=[
            attr("attemptId", "String"),
            attr("score", "decimal"),
            attr("passed", "boolean", isDerived=True),
            attr("attemptedAt", "DateTime"),
        ],
    )
    v2.add_relation(sample, "composition", "Enrollment", "QuizAttempt", from_multiplicity="1", to_multiplicity="0..*", label="quizAttempts")
    v2.add_relation(sample, "association", "QuizAttempt", "Quiz", from_multiplicity="0..*", to_multiplicity="1", label="quiz")
    v2.add_constraint(sample, "QuizAttempt", "derivation", "QuizAttempt.passed is computed once when scored: score >= quiz.passScore.")
    _replace_text(
        sample,
        "class",
        "Enrollment.completed is true",
        "Enrollment.completed is true when every mandatory Module is completed and every mandatory Quiz has a passed QuizAttempt for that Enrollment.",
    )
    notes.append("class: added per-Enrollment QuizAttempt so quiz passes are per student")
    notes.append("usecase.relations: Enroll in Course includes Verify Enrollment Payment")


def repair_135(sample: dict[str, Any], notes: list[str]) -> None:
    v2.add_usecase_relation(sample, "include", "Enroll in Course", "Process Enrollment Payment")
    notes.append("usecase.relations: Enroll in Course includes Process Enrollment Payment")


def repair_136(sample: dict[str, Any], notes: list[str]) -> None:
    v2.remove_attr(class_by_name(sample, "DeliveryTask"), "assignedDriverId")
    notes.append("class: removed assignedDriverId string duplicating the assignedDriver association")


def repair_141(sample: dict[str, Any], notes: list[str]) -> None:
    relation_between(sample, "Shipment", "Package", "packages")["fromMultiplicity"] = "0..1"
    notes.append("class.relations: Package may exist before joining a Shipment (whole side 1 -> 0..1)")


def repair_142(sample: dict[str, Any], notes: list[str]) -> None:
    drop_actor_association(sample, "Courier", "Handle Failed Delivery")
    v2.add_usecase_relation(sample, "extend", "Handle Failed Delivery", "Record Delivery Attempt", condition="Customer is unavailable")
    notes.append("usecase.relations: failed-delivery handling extends Record Delivery Attempt instead of a Courier goal")


def repair_144(sample: dict[str, Any], notes: list[str]) -> None:
    status = v2.usecase_by_name(sample, "View Shipment Status")
    status["description"] = "Customer views the current status, location, and estimated delivery time."
    history = v2.add_usecase(sample, "View Shipment History", "Sender or Recipient views the detailed StatusHistory.")
    v2.add_usecase_relation(sample, "association", "Customer", "View Shipment History")
    constraint(sample, "usecase", "views detailed StatusHistory")["target"] = history["id"]
    notes.append("usecase: split restricted detailed-history viewing from status viewing; declared large size needs 11+ use cases")


def repair_149(sample: dict[str, Any], notes: list[str]) -> None:
    _replace_text(
        sample,
        "usecase",
        "Packet has unique Device ID",
        "Packet carries a registered Device ID and a valid timestamp; a malformed or unknown packet logs CommunicationError and is ignored.",
    )
    packet_rule = constraint(sample, "class", "Device ID is unique and timestamp is valid")
    packet_rule["category"] = "precondition"
    packet_rule["text"] = "Each packet carries the registered Device ID of its SensorNode and a valid timestamp."
    _replace_text(sample, "class", "sensorId is unique within its Asset", "SensorNode sensorId (Device ID) is globally unique.")
    combined = v2.usecase_by_name(sample, "Complete Maintenance and Report")
    combined["name"] = "Complete Maintenance Task"
    combined["description"] = "Engineer completes a task and updates the Asset last service date."
    report = v2.add_usecase(sample, "Generate Performance Report", "Engineer generates a historical performance report for a production line.")
    v2.add_usecase_relation(sample, "association", "Maintenance Engineer", "Generate Performance Report")
    constraint(sample, "usecase", "generates historical production-line report")["target"] = report["id"]
    notes.append("constraints: Device ID uniqueness belongs to SensorNode, not to every TelemetryPacket")
    notes.append("usecase: split maintenance completion and performance reporting into separate goals")


REPAIRS: dict[str, Callable[[dict[str, Any], list[str]], None]] = {
    "sample_100": repair_100,
    "sample_102": repair_102,
    "sample_109": repair_109,
    "sample_116": repair_116,
    "sample_117": repair_117,
    "sample_119": repair_119,
    "sample_121": repair_121,
    "sample_124": repair_124,
    "sample_125": repair_125,
    "sample_126": repair_126,
    "sample_128": repair_128,
    "sample_131": repair_131,
    "sample_133": repair_133,
    "sample_134": repair_134,
    "sample_135": repair_135,
    "sample_136": repair_136,
    "sample_141": repair_141,
    "sample_142": repair_142,
    "sample_144": repair_144,
    "sample_149": repair_149,
}


def build() -> tuple[dict[str, bytes], dict[str, Any]]:
    candidates, source_manifest_hash = load_candidates(SOURCE)
    files: dict[str, bytes] = {}
    rows: list[dict[str, Any]] = []
    ledger: list[dict[str, Any]] = []
    source_rows = {row["sampleId"]: row for row in json.loads((SOURCE / "manifest.json").read_text(encoding="utf-8"))["samples"]}
    for source, source_hash in candidates:
        sample_id = str(source["id"])
        relative = f"accepted/{sample_id}.json"
        repair = REPAIRS.get(sample_id)
        notes: list[str] = []
        if repair is None:
            payload = (SOURCE / relative).read_bytes()
            producer = source_rows[sample_id]["producer"]
        else:
            sample = copy.deepcopy(source)
            repair(sample, notes)
            v2.canonicalize_ids(sample)
            try:
                sample["usecase"] = parse_diagram(stable(sample["usecase"]), "usecase", normalize_ids=False).value
                sample["class"] = parse_diagram(stable(sample["class"]), "class", normalize_ids=False).value
                canonical = validate_sample(sample)
            except Exception as exc:
                raise RuntimeError(f"{sample_id}: repaired sample failed gates: {getattr(exc, 'errors', exc)}") from exc
            if canonical["requirements"] != source["requirements"]:
                raise ValueError(f"{sample_id}: immutable requirements changed")
            payload = stable(canonical, pretty=True).encode("utf-8")
            producer = PRODUCER
        target_hash = v2.sha_bytes(payload)
        if repair is not None and target_hash == source_hash:
            raise ValueError(f"{sample_id}: declared repair changed nothing")
        files[relative] = payload
        rows.append({"sampleId": sample_id, "path": relative, "sha256": target_hash, "sourceSha256": source_hash, "producer": producer})
        ledger.append(
            {
                "sampleId": sample_id,
                "sourceDataset": "candidate-v2",
                "sourceSha256": source_hash,
                "targetSha256": target_hash,
                "requirementsSha256": v2.sha_text(source["requirements"]),
                "reviewer": REVIEWER,
                "repairPolicyVersion": REPAIR_POLICY_VERSION,
                "changed": repair is not None,
                "changes": notes,
            }
        )
    manifest = {
        "reviewedDatasetVersion": DATASET_VERSION,
        "repairPolicyVersion": REPAIR_POLICY_VERSION,
        "schemaVersion": "1.2",
        "sourceManifestSha256": source_manifest_hash,
        "firstSample": "sample_100",
        "lastSample": "sample_149",
        "count": len(rows),
        "status": "candidate-v3-pending-strong-judge-dedup-review-approval",
        "lineage": (
            "agent-curated repairs: candidate-v1 -> v2 (AI-track agent) -> v3 (independent AI review); "
            "not represented as teacher-generated output"
        ),
        "samples": rows,
    }
    files["manifest.json"] = stable(manifest, pretty=True).encode("utf-8")
    files["repair_ledger.jsonl"] = "".join(stable(row) + "\n" for row in ledger).encode("utf-8")
    changed = sum(bool(row["changed"]) for row in ledger)
    summary = {
        "sourceCount": len(candidates),
        "changed": changed,
        "unchanged": len(ledger) - changed,
        "sourceManifestSha256": source_manifest_hash,
        "manifestSha256": v2.sha_bytes(files["manifest.json"]),
        "ledgerSha256": v2.sha_bytes(files["repair_ledger.jsonl"]),
    }
    return files, summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    files, summary = build()
    if args.check:
        drift = [name for name, payload in files.items() if not (OUTPUT / name).is_file() or (OUTPUT / name).read_bytes() != payload]
        extras = sorted(
            f"accepted/{path.name}" for path in (OUTPUT / "accepted").glob("*.json") if f"accepted/{path.name}" not in files
        )
        if drift or extras:
            raise SystemExit(f"repair-v3 check failed: drift={drift} extras={extras}")
        print("repair-v3 check: OK " + stable(summary))
        return 0
    for name, payload in files.items():
        target = OUTPUT / name
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(target.suffix + ".tmp")
        temporary.write_bytes(payload)
        os.replace(temporary, target)
    print("repair-v3: OK " + stable(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

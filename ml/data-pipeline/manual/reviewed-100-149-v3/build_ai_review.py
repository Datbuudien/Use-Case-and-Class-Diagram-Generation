"""Write the 2026-09-27 independent AI review of candidate-v2/v3 as hash-bound records.

The project owner delegated the PLAN §8.2 [7] review to an AI reviewer on 2026-09-27 and asked
not to fill the CSV by hand. This is therefore an AI review, recorded as review kind
"ai-delegated"; it is never presented as a human review.

Outputs (both regenerated deterministically, `--check` verifies them):
- ai-review-v2.jsonl: decision and findings (exact JSON paths) for every candidate-v2 file.
- ai-review-decisions.jsonl: accept decisions bound to the reviewed candidate-v3 hashes plus the
  similarity-pair decisions, consumed by `python -m pipeline review-apply`.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "reviewed-100-149-v2"
REVIEWER = "independent-ai-review (delegated by the project owner; not a human review)"
REVIEWED_AT = "2026-09-27"

# Material findings on candidate-v2 (paths index the v2 JSON). Each was repaired in candidate-v3.
FIX: dict[str, list[tuple[str, str]]] = {
    "sample_100": [("usecase.useCases[2]", "Process Payment is reachable only from the secondary gateway; Place Order must include it")],
    "sample_102": [("class.relations[1], class.relations[6]", "LineItem whole-side multiplicity 1 contradicts class.constraints[7] 'cart or order, never both'")],
    "sample_109": [
        ("usecase.constraints[0], class.constraints[3]", "legal-hold and overdraft rules reference data that is not modelled"),
        ("class.classes[1..3]", "money typed double while operations use decimal"),
        ("class.constraints[0..1]", "uniqueness rules filed under invariant"),
    ],
    "sample_116": [
        ("class.relations[15..16]", "abstract Transaction forces exactly one source and destination Account; wrong for deposits, withdrawals and wires (strong-judge rejection)"),
        ("class.classes[14].attributes[0]", "destinationAccountNumber duplicates the destination association"),
        ("class.classes[5].methods[1]", "processWireTransfer lacks its source account and bank"),
    ],
    "sample_117": [
        ("class.relations[6]", "cash/ATM withdrawals cannot have a mandatory destination Account"),
        ("class.classes[2].attributes[0]", "stated 50.00 limit must be a static constant; 5000.00 threshold likewise"),
    ],
    "sample_119": [("usecase.actors[2]", "Patient actor has no use case; the requirements give it no action")],
    "sample_121": [("usecase.constraints[0]", "email uniqueness is invented; requirement says valid email")],
    "sample_124": [("usecase.constraints[0]", "email uniqueness is invented; requirement says verified email")],
    "sample_125": [("usecase.constraints[0], class.constraints[0]", "uniqueness key misstated as NIN plus contact information")],
    "sample_126": [
        ("usecase.relations[10]", "system late-cancellation handling modelled as a Patient goal; must extend Cancel Appointment"),
        ("class.classes[2..4].attributes[0]", "specialty, deskNumber and adminLevel are not in the requirements"),
        ("usecase.constraints[0], class.constraints[0]", "NHS-number uniqueness is invented; requirement says valid"),
    ],
    "sample_128": [("class.classes[2].attributes[2]", "tuition balance on Enrollment is checked before the Enrollment exists; belongs to the student")],
    "sample_131": [("class.classes[2].attributes[2]", "tuition balance on Enrollment is checked before the Enrollment exists; belongs to the student")],
    "sample_133": [
        ("usecase.relations[3], usecase.relations[7]", "system notification and quiz generation modelled as Student/Instructor goals"),
        ("usecase.useCases[2]", "payment use case is not included by Enroll in Course"),
        ("class.classes[5].attributes[3]", "per-student completion percentage stored on the shared Course"),
    ],
    "sample_134": [
        ("class.constraints[8]", "completion derivation needs per-student quiz passes that are not modelled"),
        ("usecase.useCases[2]", "payment verification is not included by Enroll in Course"),
    ],
    "sample_135": [("usecase.useCases[4]", "payment use case is not included by Enroll in Course")],
    "sample_136": [("class.classes[3].attributes[2]", "assignedDriverId string duplicates the assignedDriver association")],
    "sample_141": [("class.relations[4]", "whole side 1 forces every Package into a Shipment, contradicting class.constraints[7]")],
    "sample_142": [("usecase.relations[7]", "system failed-delivery handling modelled as a Courier goal; must extend Record Delivery Attempt")],
    "sample_144": [("usecase.useCases", "declared large but has 10 use cases (taxonomy 11-15)")],
    "sample_149": [
        ("class.constraints[0], usecase.constraints[2]", "Device ID uniqueness applied to every telemetry packet"),
        ("usecase.useCases[7]", "maintenance completion and performance reporting merged into one goal"),
    ],
}

# Non-blocking observations on accepted candidate-v2 files.
WARN: dict[str, str] = {
    "sample_101": "Product.state and Order.status are Strings",
    "sample_103": "duplicate total-greater-than-zero constraints; Order has no total attribute",
    "sample_104": "SalesReport.totalSales not marked derived; duplicate SKU uniqueness",
    "sample_105": "Order.status is a String; passwordHash not in requirements",
    "sample_106": "duplicate constraints; Order.totalAmount not marked derived",
    "sample_107": "SalesReport.totalSales not marked derived",
    "sample_108": "estimatedDeliveryDate duplicated on Order and Shipment",
    "sample_110": "transaction fee not modelled",
    "sample_111": "Transaction.status is a String",
    "sample_112": "duplicate transfer-failure constraints",
    "sample_113": "none material",
    "sample_114": "BankTeller class has no associations",
    "sample_115": "accruedInterest derivation does not state when it is recomputed",
    "sample_118": "Appointment.status is a String; shift-overlap rule stated twice",
    "sample_120": "Appointment.status is a String",
    "sample_122": "ConsultationType literals are not named in the requirements",
    "sample_123": "BillingRecord.view() is a generic getter",
    "sample_127": "Course.status is a String",
    "sample_129": "enrolledCount and isFull() lack a derivation constraint",
    "sample_130": "Submission.status is a String",
    "sample_132": "status Strings; payment use case not included by enrollment",
    "sample_137": "none material",
    "sample_138": "failureReason parameter not nullable; DriverProfile.status is a String",
    "sample_139": "Route.modify() is vague",
    "sample_140": "Customer versus sender relation is implicit",
    "sample_143": "failure reason code and maximum driving hours not stored",
    "sample_145": "Alert.priority is a String",
    "sample_146": "report uptime metric not modelled",
    "sample_147": "Device.status is a String",
    "sample_148": "User.role is a String",
}

# All 22 embedding-candidate pairs (cosine > 0.92). Requirements are unchanged since candidate-v1.
PAIRS: list[tuple[str, str, str]] = [
    ("sample_138", "sample_141", "different size; 141 adds warehouse packages, signature and GPS"),
    ("sample_114", "sample_117", "shared open/transfer/freeze stories, but 117 adds manager-signed withdrawals and different limits; size differs"),
    ("sample_146", "sample_149", "different state machines, maintenance scheduling and reports"),
    ("sample_129", "sample_132", "different enrollment, lesson and submission rules"),
    ("sample_137", "sample_140", "different lifecycle, signature and reschedule rules"),
    ("sample_131", "sample_134", "134 adds forum, certificates, rubrics and settings"),
    ("sample_120", "sample_123", "different identifiers, slot states and cancellation"),
    ("sample_136", "sample_139", "GPS radius rule versus multi-package routes and invoices"),
    ("sample_104", "sample_107", "returns and reports versus registration, credit limit and gateway"),
    ("sample_128", "sample_131", "131 extends 128's workflows; distinct size variants kept in one split"),
    ("sample_141", "sample_144", "144 adds heavy loads, licences, hubs and cancellation"),
    ("sample_111", "sample_114", "same story topics with materially different rules"),
    ("sample_138", "sample_144", "different actors and workflows"),
    ("sample_112", "sample_115", "loans and overdraft versus risk profile, interest and locked logs"),
    ("sample_132", "sample_135", "135 adds archiving, revisions and deadline override"),
    ("sample_111", "sample_117", "different limits, actors and withdrawal authorization"),
    ("sample_122", "sample_125", "room shifts and billing versus vitals, referrals and insurance"),
    ("sample_145", "sample_148", "similar alert core, different entities and deletion/permission rules"),
    ("sample_110", "sample_113", "interest-rate signatures versus statements, limits and closure"),
    ("sample_121", "sample_124", "operating hours and lockout versus check-in, allergies and billing"),
    ("sample_119", "sample_122", "nurse administration versus departments, shifts and pharmacist"),
    ("sample_140", "sample_144", "signature and reschedule versus heavy loads, licences and hubs"),
]


def _manifest_hashes(root: Path) -> dict[str, str]:
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    return {row["sampleId"]: row["sha256"] for row in manifest["samples"]}


def _jsonl(rows: list[dict[str, object]]) -> str:
    return "".join(json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n" for row in rows)


def build() -> dict[str, str]:
    v2 = _manifest_hashes(SOURCE)
    v3 = _manifest_hashes(HERE)
    if set(FIX) & set(WARN) or set(FIX) | set(WARN) != set(v2):
        raise ValueError("every candidate needs exactly one AI review outcome")
    ledger = {json.loads(line)["sampleId"]: json.loads(line) for line in (HERE / "repair_ledger.jsonl").read_text(encoding="utf-8").splitlines()}
    if {sample_id for sample_id, row in ledger.items() if row["changed"]} != set(FIX):
        raise ValueError("candidate-v3 must change exactly the samples with material findings")
    findings = [
        {
            "sampleId": sample_id,
            "sampleSha256": v2[sample_id],
            "dataset": "candidate-v2",
            "decision": "fix" if sample_id in FIX else "accept",
            "findings": [{"path": path, "message": message} for path, message in FIX.get(sample_id, [])],
            "warnings": [] if sample_id in FIX else [WARN[sample_id]],
            "reviewer": REVIEWER,
            "reviewedAt": REVIEWED_AT,
        }
        for sample_id in sorted(v2)
    ]
    decisions: list[dict[str, object]] = [
        {
            "type": "sample",
            "sampleId": sample_id,
            "sampleSha256": v3[sample_id],
            "decision": "accept",
            "reviewer": REVIEWER,
            "reviewedAt": REVIEWED_AT,
            "notes": "repaired in candidate-v3 and re-reviewed" if sample_id in FIX else "accepted in candidate-v2 review; file unchanged",
        }
        for sample_id in sorted(v3)
    ]
    decisions += [
        {"type": "pair", "left": left, "right": right, "decision": "keep_both", "reviewer": REVIEWER, "reviewedAt": REVIEWED_AT, "notes": note}
        for left, right, note in PAIRS
    ]
    return {"ai-review-v2.jsonl": _jsonl(findings), "ai-review-decisions.jsonl": _jsonl(decisions)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    outputs = build()
    for name, text in outputs.items():
        path = HERE / name
        if args.check:
            if not path.is_file() or path.read_text(encoding="utf-8") != text:
                raise SystemExit(f"ai-review check drift: {name}")
        else:
            path.write_text(text, encoding="utf-8", newline="\n")
    print(f"ai-review: {'check ' if args.check else ''}OK fix={len(FIX)} accept={50 - len(FIX)} pairs={len(PAIRS)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

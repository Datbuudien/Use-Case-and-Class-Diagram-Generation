"""Independent, read-only verification of candidate sample_100..149."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any


HERE = Path(__file__).resolve().parent
ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT / "ml/schema"), str(ROOT / "ml/data-pipeline")]

from pipeline.config import load_taxonomy  # noqa: E402
from pipeline.generator import seeds  # noqa: E402
from pipeline.validation import parse_diagram, validate_sample  # noqa: E402

# This evidence was generated with diagram prompt 1.0.0; keep its job ids stable across prompt bumps.
V0_PROMPT_VERSION = "1.0.0"


REQUIRED_CLASSES = {
    "sample_100": {"Customer", "Product", "ShoppingCart", "Order", "OrderItem"},
    "sample_101": {"Customer", "Product", "Inventory", "ShoppingCart", "Order"},
    "sample_102": {"Customer", "Product", "ShoppingCart", "Order", "Payment", "StockLog"},
    "sample_103": {"Customer", "Account", "Product", "Category", "ShoppingCart", "Order", "Payment", "ShippingAddress", "StoreManager", "PriceChangeLog"},
    "sample_104": {"Customer", "Product", "ShoppingCart", "Order", "ShippingAddress", "PaymentMethod", "SalesReport"},
    "sample_105": {"Customer", "Account", "Product", "Category", "ShoppingCart", "Order", "Payment", "Shipment", "Address", "Inventory"},
    "sample_106": {"Product", "Category", "Brand", "Supplier", "ShoppingCart", "Order", "Shipment", "PaymentMethod", "DiscountCoupon", "CustomerProfile"},
    "sample_107": {"Customer", "Administrator", "WarehouseStaff", "Product", "Category", "Brand", "Cart", "Order", "ShippingAddress", "Payment", "SalesReport"},
    "sample_108": {"RegisteredUser", "Administrator", "WarehouseStaff", "Product", "Cart", "Order", "ShippingAddress", "Payment", "Shipment", "CustomerProfile"},
    "sample_109": {"Customer", "Account", "Transaction", "CreditLimit"},
    "sample_110": {"Customer", "Account", "Transaction", "UserCredentials", "InterestRateParameter"},
    "sample_111": {"Customer", "CustomerAccount", "SavingsAccount", "CheckingAccount", "Transaction", "AuditLog"},
    "sample_112": {"Customer", "Account", "SavingsAccount", "CheckingAccount", "TransactionRecord", "Loan", "UserSession", "RepaymentSchedule", "TransferFailureNotification", "OverdraftProtection"},
    "sample_113": {"Customer", "BankTeller", "SystemAdministrator", "Account", "Transaction", "AuditLog"},
    "sample_114": {"Customer", "BankTeller", "SystemAdministrator", "Account", "SavingsAccount", "Transaction", "AuditLog"},
    "sample_115": {"CustomerProfile", "RiskProfile", "Account", "SavingsAccount", "CurrentAccount", "FixedTermAccount", "Transaction", "InterestRateSchedule", "TransactionLog", "SecureSession", "FailureEvent", "SecurityAlert", "FraudDetectionEngine"},
    "sample_116": {"Customer", "Account", "Transaction", "DebitCard", "BankTeller", "BranchManager", "SavingsAccount", "CheckingAccount", "WireTransferTransaction", "AccountStatement", "BranchReport"},
    "sample_117": {"Customer", "Account", "SavingsAccount", "CheckingAccount", "AccountApplication", "Transaction", "TransactionLedger", "WithdrawalAuthorization", "DigitalSignature", "AuditLog", "BankTeller", "BankManager", "SystemAdministrator", "ACHSettlement"},
    "sample_118": {"Patient", "Practitioner", "Appointment", "Consultation", "Prescription", "Medication", "AppointmentStatus"},
    "sample_119": {"Patient", "Doctor", "Appointment", "MedicalRecord", "Prescription"},
    "sample_120": {"Patient", "Staff", "Appointment", "MedicalRecord", "Prescription"},
    "sample_121": {"UserAccount", "AmendmentRecord", "MedicalRecord", "Prescription"},
    "sample_122": {"Patient", "Practitioner", "ConsultationRoom", "Appointment", "Consultation", "Invoice", "UserAccount"},
    "sample_123": {"Patient", "Doctor", "Receptionist", "Administrator", "Appointment", "TimeSlot", "MedicalRecord", "Consultation", "Prescription", "Medication", "DoctorSchedule", "BillingRecord"},
    "sample_124": {"UserAccount", "MedicationAlert", "AuditLog", "AllergyProfile", "Invoice", "Payment"},
    "sample_125": {"Diagnosis", "Payment", "AuditLog", "InsuranceClaim", "Invoice", "ClinicalEncounter"},
    "sample_126": {"Patient", "Staff", "Doctor", "Receptionist", "Administrator", "Schedule", "LeavePeriod", "Appointment", "Encounter", "ClinicalRecord", "ClinicalNote", "Diagnosis", "Prescription", "LateCancellationAlert"},
    "sample_127": {"User", "Course", "Enrollment", "Lesson", "Assessment"},
    "sample_128": {"User", "Course", "Enrollment", "Assignment", "Submission", "Transcript"},
    "sample_129": {"User", "Course", "Enrollment", "Lesson", "Assessment"},
    "sample_130": {"UserAccount", "Student", "Instructor", "Administrator", "PaymentMethod", "Course", "Enrollment", "Module", "Lesson", "Assignment", "Submission", "Grade"},
    "sample_131": {"User", "Course", "Enrollment", "LearningMaterial", "Assignment", "Submission", "Grade", "Notification", "AuditLog"},
    "sample_132": {"User", "Student", "Instructor", "Administrator", "Course", "Module", "Lesson", "Assignment", "AssignmentTask", "Enrollment", "PaymentTransaction", "Submission"},
    "sample_133": {"UserAccount", "Student", "Instructor", "Administrator", "CourseCatalog", "Course", "Module", "Lesson", "Quiz", "PaymentTransaction", "Enrollment", "PaymentFailureNotification", "Gradebook", "Certificate"},
    "sample_134": {"Course", "Module", "Enrollment", "PaymentTransaction", "AssignmentSubmission", "GradingRubric", "Certificate", "ForumThread"},
    "sample_135": {"CourseCatalog", "Course", "Module", "Enrollment", "PaymentTransaction", "Submission", "Gradebook"},
    "sample_136": {"Shipment", "Vehicle", "Route", "DeliveryTask", "Driver"},
    "sample_137": {"SenderAccount", "Shipment", "DriverAssignment", "Location"},
    "sample_138": {"Shipment", "Vehicle", "Route", "DeliveryTask", "DriverProfile"},
    "sample_139": {"Shipment", "Package", "Vehicle", "Route", "Driver", "Warehouse", "Customer", "DeliveryTask", "Invoice"},
    "sample_140": {"Shipment", "Package", "Driver", "Vehicle", "Customer", "Recipient", "Signature", "Warehouse", "Notification"},
    "sample_141": {"Shipment", "Vehicle", "Route", "DeliveryTask", "DriverProfile", "Warehouse", "CustomerAccount", "Package", "GPSLog", "Signature"},
    "sample_142": {"ShipmentOrder", "Shipment", "Fleet", "Courier", "DeliveryAttempt", "DeliveryConfirmation", "DeliveryLog"},
    "sample_143": {"Shipment", "Package", "Vehicle", "LicenseRequirement", "Route", "PaymentTransaction", "ProofOfDelivery", "PackagingInventory"},
    "sample_144": {"Shipment", "TrackingNumber", "Sender", "Recipient", "Driver", "Vehicle", "License", "Package", "Hub", "Route", "Dispatcher", "Customer", "Warehouse", "StatusHistory", "GPSCoordinate", "Weight", "DeliveryWindow", "Notification", "HeavyLoadFlag", "CancellationRequest"},
    "sample_145": {"Sensor", "Machine", "Alert", "MaintenanceLog"},
    "sample_146": {"Sensor", "Asset", "TelemetryReading", "Alert", "MaintenanceLog", "PerformanceReport"},
    "sample_147": {"Sensor", "Device", "Alert", "Threshold", "MaintenanceLog"},
    "sample_148": {"Sensor", "Device", "TelemetryData", "Alert", "MaintenanceLog", "Asset", "Threshold", "User", "Notification", "ConnectionError", "SystemAlert"},
    "sample_149": {"SensorNode", "Asset", "TelemetryPacket", "CommunicationError", "AlertRecord", "MaintenanceTask", "MaintenanceEngineer", "SystemAdministrator", "PerformanceReport", "ThresholdSetting"},
}

REQUIRED_USECASES = {
    "sample_100": {"Browse Catalog and Manage Cart", "Place Order", "Process Payment", "Manage Product Catalog", "Ship Order"},
    "sample_101": {"Browse Catalog and Manage Cart", "Place and Pay Order", "Track Order", "Manage Products and Inventory", "Fulfill or Cancel Order"},
    "sample_102": {"Add Product to Cart", "Place Order", "Process Payment", "Update Product Availability"},
    "sample_103": {"Create Account", "Manage Shopping Cart", "Checkout Order", "Process Payment", "Manage Product Catalog", "View Order History"},
    "sample_104": {"Manage Shopping Cart", "Place Order", "Manage Product Catalog", "Manage User Accounts", "Fulfill Order", "Process Return"},
    "sample_105": {"Manage Shopping Cart", "Place Order", "Process Payment", "Manage Product Inventory", "Update Order Fulfillment Status"},
    "sample_106": {"Register Account", "Checkout Order", "Process Payment", "Apply Coupon", "Manage Shipping", "Process Refund"},
    "sample_107": {"Register Account", "Manage Shopping Cart", "Checkout and Place Order", "Cancel Pending Order", "Manage Product Catalog", "Dispatch Order", "Authorize Transaction"},
    "sample_108": {"Browse Product Catalog", "Register Account", "Manage Shopping Cart", "Checkout Order", "Process Payment", "Process Shipment", "Issue Refund", "Track Order"},
    "sample_109": {"Open Account", "Fund Transfer", "Request Credit Limit Increase"},
    "sample_110": {"Open Savings Account", "Perform Funds Transfer", "Process Cash Deposit", "Manage User Access", "Authorize Interest Rate Changes"},
    "sample_111": {"Transfer Funds", "Open Savings Account", "Freeze Account", "Record Audit Event"},
    "sample_112": {"Transfer Funds", "Authorize Transfer", "Deposit Funds", "Withdraw Funds", "Apply for Loan", "Authenticate User"},
    "sample_113": {"Open Savings Account", "Deposit Funds", "Transfer Funds", "Process Withdrawal", "Close Account", "Manage User Access", "Audit Logs"},
    "sample_114": {"Open Savings Account", "Verify Customer Identity", "Transfer Funds", "Process Cash Deposit", "Freeze Account", "Audit Account Status Change"},
    "sample_115": {"Authenticate Secure Session", "Transfer Funds", "Open Account", "Process Cash Withdrawal", "Define Interest Rate Schedule", "Audit Transaction Logs", "Freeze Suspicious Accounts"},
    "sample_116": {"Open Savings Account", "Withdraw Funds", "Transfer Funds", "Request Debit Card", "Process Wire Transfer", "Close Account", "Freeze Account", "Authorize Transaction", "Generate Performance Report"},
    "sample_117": {"Submit Savings Account Application", "Validate Customer Identity", "Verify Minimum Initial Deposit", "Open Savings Account", "Transfer Funds", "Record Ledger Transaction", "Request High Value Withdrawal", "Authorize High Value Withdrawal", "Freeze Suspicious Account", "Block Frozen Account Activity", "Audit Account Freeze"},
    "sample_118": {"Review Appointment Request", "Conduct Consultation", "Cancel Appointment"},
    "sample_119": {"Complete Consultation", "Administer Medication"},
    "sample_120": {"Book Appointment", "Create Prescription", "View Medical History"},
    "sample_121": {"Authenticate User", "Authorize Controlled Substances"},
    "sample_122": {"View Medical History", "Authenticate Practitioner", "Generate Consultation Invoice"},
    "sample_123": {"Record Consultation", "View Doctor Schedule", "Cancel Appointment", "Manage Billing Module"},
    "sample_124": {"Authenticate Staff", "Record Medical History Audit", "Handle Medication Alert"},
    "sample_125": {"View Medical History", "Manage Clinic Schedule", "Manage Audit Logs", "Process Insurance Claim"},
    "sample_126": {"Register Patient Account", "Schedule Appointment", "Record Clinical Note", "Manage Staff Credentials", "Cancel Appointment", "Handle Late Cancellation"},
    "sample_127": {"Manage Course Content", "Browse and Enroll in Course", "Complete Assessment", "Administer Platform"},
    "sample_128": {"Browse Course Catalog", "Enroll in Course", "Submit Assignment", "Manage Course Delivery", "Manage User Accounts"},
    "sample_129": {"Enroll in Course", "Create and Publish Lesson", "Complete Assessment", "Manage User Accounts"},
    "sample_130": {"Enroll in Course", "Manage Course Content", "Submit Lesson for Review", "Review Lesson", "Submit Assignment", "Grade Submission"},
    "sample_131": {"Enroll in Course", "Submit Assignment", "View Grades", "Upload Learning Material", "Grade Assignment", "Audit System Logs", "Approve Course Content"},
    "sample_132": {"Authenticate User", "Enroll in Course", "Process Enrollment Payment", "Upload Lesson", "Submit Assignment", "Manage User Accounts"},
    "sample_133": {"Enroll in Course", "Process Payment Transaction", "Notify Payment Failure", "Manage Course Content", "Generate Module Quiz", "Complete Quiz", "Suspend User Account", "Issue Course Certificate"},
    "sample_134": {"Enroll in Course", "Verify Enrollment Payment", "Submit Assignment", "Grade Submission", "Manage User Accounts", "Manage Finance and Platform Settings"},
    "sample_135": {"Browse and Search Catalog", "Process Enrollment Payment", "Submit Assignment", "Approve Submission Revision", "Override Assignment Deadline"},
    "sample_136": {"Create Shipment", "Assign Delivery Task", "Complete or Report Delivery", "Track Shipment"},
    "sample_137": {"Create Shipment", "Assign Driver", "Update Shipment Status", "Track Shipment"},
    "sample_138": {"Create Shipment", "Assign Route", "Update Delivery Task", "Track Shipment"},
    "sample_139": {"Create Shipment", "Accept Delivery Task", "Update Package Status", "Download Invoice", "Modify Route"},
    "sample_140": {"Create Shipment Record", "Assign Driver and Vehicle", "Record Delivered Shipment", "Report Delivery Failure", "Reschedule Failed Delivery"},
    "sample_141": {"Assign Shipment to Driver", "Complete Delivery Task", "Report Delivery Failure", "Register Warehouse Package", "Add Package to Shipment"},
    "sample_142": {"Create Shipment Order", "Validate Destination Service Area", "Assign Delivery Vehicle", "Record Delivery Attempt", "Handle Failed Delivery", "Confirm Successful Delivery"},
    "sample_143": {"Create Shipment Request", "Pay Shipping Fee", "Cancel Pending Shipment", "Reassign After Breakdown", "Complete Delivery", "Manage User Credentials"},
    "sample_144": {"Create Shipment", "Flag Heavy Load", "Assign Driver and Vehicle", "Scan Package into Hub", "Request Shipment Cancellation", "Reject Late Cancellation"},
    "sample_145": {"Process Sensor Data", "Generate Threshold Alert", "Acknowledge Alert", "Record Maintenance"},
    "sample_146": {"Configure Monitoring Access and Thresholds", "Monitor Asset Telemetry", "Handle Hardware Alert", "Submit Maintenance Log", "Analyze Plant Performance"},
    "sample_147": {"Monitor Real Time Sensor Data", "Handle Safety Alert", "Configure Sensor Threshold", "Log Device Repair"},
    "sample_148": {"Transmit Telemetry Data", "Evaluate Asset Threshold", "Create Maintenance Log", "Complete Device Repair", "Manage User Permissions", "Delete Asset"},
    "sample_149": {"Configure Asset Threshold", "Manage Device Lifecycle", "Transmit Telemetry Packet", "Handle Threshold Alert", "Schedule Maintenance Task", "Complete Maintenance and Report"},
}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def compact_sha(value: Any) -> str:
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--plantuml-jar", type=Path)
    args = parser.parse_args()
    if args.plantuml_jar is not None:
        require(args.plantuml_jar.is_file(), f"PlantUML JAR not found: {args.plantuml_jar}")

    manifest = json.loads((HERE / "manifest.json").read_text(encoding="utf-8"))
    require(manifest["status"] == "candidate-pending-judge-dedup-human-review", "manifest overclaims clean status")
    require(manifest["count"] == 50 and len(manifest["samples"]) == 50, "manifest does not contain 50 candidates")
    expected_ids = [f"sample_{number}" for number in range(100, 150)]
    require([row["sampleId"] for row in manifest["samples"]] == expected_ids, "manifest IDs are not exactly sample_100..149")

    taxonomy = load_taxonomy(ROOT / "ml/data-pipeline/config/taxonomy.yaml")
    seed_by_id = {seed.sample_id: seed for seed in seeds(taxonomy, 50)}
    stage_rows = [json.loads(line) for line in (ROOT / "ml/data-pipeline/datasets/raw/pilot-3.5-controlled-v4/stages.jsonl").read_text(encoding="utf-8").splitlines() if line]
    requirements_by_job = {row["jobId"]: row["requirements"] for row in stage_rows if row.get("stage") == "requirements"}
    require(len(requirements_by_job) == 50, "requirements source is not the frozen 50-record set")

    ledger_rows = [json.loads(line) for line in (HERE / "ledger.jsonl").read_text(encoding="utf-8").splitlines() if line]
    require(len(ledger_rows) == 36, "review ledger must have two diagram rows for each sample_100..117")
    ledger = {(row["sampleId"], row["diagram"]): row for row in ledger_rows}
    require(len(ledger) == 36, "review ledger contains duplicate sample/diagram keys")

    rendered = 0
    methods = 0
    constraints = 0
    for entry in manifest["samples"]:
        sample_id = entry["sampleId"]
        path = (HERE / entry["path"]).resolve()
        require(path.is_file(), f"{sample_id}: referenced file missing")
        require(hashlib.sha256(path.read_bytes()).hexdigest() == entry["sha256"], f"{sample_id}: manifest file hash mismatch")
        sample = json.loads(path.read_text(encoding="utf-8"))
        seed = seed_by_id[sample_id]
        requirement = requirements_by_job[seed.job_id_for(V0_PROMPT_VERSION)]
        require(sample["id"] == sample_id and sample["schemaVersion"] == "1.2", f"{sample_id}: identity/schema mismatch")
        require(sample["requirements"] == requirement, f"{sample_id}: immutable requirements changed")
        expected_domain = seed.domain.name if sample_id <= "sample_117" else seed.domain.id
        require(sample["domain"] == expected_domain and sample["size"] == seed.size.id, f"{sample_id}: taxonomy metadata mismatch")
        require(sample["style"] == (seed.style.sampleValue or seed.style.id) and sample["language"] == "en", f"{sample_id}: style/language mismatch")
        require(seed.size.minUseCases <= len(sample["usecase"]["useCases"]) <= seed.size.maxUseCases, f"{sample_id}: use-case count outside taxonomy")
        require(seed.size.minClasses <= len(sample["class"]["classes"]) <= seed.size.maxClasses, f"{sample_id}: class count outside taxonomy")
        actor_ids = {item["id"] for item in sample["usecase"]["actors"]}
        related_ids = {endpoint for relation in sample["usecase"]["relations"] for endpoint in (relation["from"], relation["to"])}
        require(not actor_ids - related_ids, f"{sample_id}: unused actor")
        sample_methods = sum(len(item["methods"]) for item in sample["class"]["classes"])
        require(sample_methods > 0, f"{sample_id}: no modeled class behavior")
        methods += sample_methods
        constraints += len(sample["usecase"]["constraints"]) + len(sample["class"]["constraints"])

        if sample_id in REQUIRED_CLASSES:
            class_names = {item["name"] for item in sample["class"]["classes"]}
            usecase_names = {item["name"] for item in sample["usecase"]["useCases"]}
            require(class_names >= REQUIRED_CLASSES[sample_id], f"{sample_id}: required business class missing")
            require(usecase_names >= REQUIRED_USECASES[sample_id], f"{sample_id}: required workflow missing")

        for kind in ("usecase", "class"):
            parsed = parse_diagram(
                json.dumps(sample[kind], ensure_ascii=False, separators=(",", ":")),
                kind,
                plantuml_jar=args.plantuml_jar,
                normalize_ids=False,
            )
            require(parsed.value == sample[kind], f"{sample_id}/{kind}: strict parse is not canonical")
            rendered += int(args.plantuml_jar is not None)
            if sample_id <= "sample_117":
                attempt = json.loads((HERE / "attempts" / f"{sample_id}.{kind}.reviewed.json").read_text(encoding="utf-8"))
                require(attempt == sample[kind], f"{sample_id}/{kind}: accepted differs from reviewed attempt")
                row = ledger[(sample_id, kind)]
                require(row["status"] == "accepted-reviewed" and row["reviewer"] == "codex-semantic-review", f"{sample_id}/{kind}: provenance invalid")
                require(row["requirementsSha256"] == hashlib.sha256(requirement.encode("utf-8")).hexdigest(), f"{sample_id}/{kind}: requirements hash mismatch")
                require(row["outputSha256"] == compact_sha(attempt), f"{sample_id}/{kind}: output hash mismatch")
                require(row["plantumlRan"] is True, f"{sample_id}/{kind}: original render proof missing")
        require(validate_sample(sample) == sample, f"{sample_id}: full-sample validation failed")

    print(f"samples=50 diagrams=100 rendered={rendered} methods={methods} constraints={constraints} PASS")


if __name__ == "__main__":
    main()

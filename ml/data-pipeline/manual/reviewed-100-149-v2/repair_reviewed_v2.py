"""Build the corrected v2 candidate set from immutable reviewed v1 sources.

The script deliberately keeps requirements byte-identical and records every
semantic repair outside the IR. It never mutates the v1 evidence directory.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[4]
PACKAGE = ROOT / "ml" / "data-pipeline"
SOURCE = PACKAGE / "manual" / "reviewed-100-149"
OUTPUT = Path(__file__).resolve().parent
sys.path.insert(0, str(PACKAGE))

from pipeline.judging import load_candidates  # noqa: E402
from pipeline.validation import parse_diagram, validate_sample  # noqa: E402

DATASET_VERSION = "candidate-v2"
REPAIR_POLICY_VERSION = "1.0.0"


def next_id(items: list[dict[str, Any]], prefix: str) -> str:
    used = {
        int(value[len(prefix) :])
        for item in items
        if (value := str(item.get("id", ""))).startswith(prefix) and value[len(prefix) :].isdigit()
    }
    return f"{prefix}{max(used, default=0) + 1}"


def stable(value: object, *, pretty: bool = False) -> str:
    if pretty:
        return json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def sha_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def sha_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def class_by_name(sample: dict[str, Any], name: str) -> dict[str, Any]:
    matches = [item for item in sample["class"]["classes"] if item["name"] == name]
    if len(matches) != 1:
        raise ValueError(f"{sample['id']}: expected one class {name!r}, found {len(matches)}")
    return matches[0]


def usecase_by_name(sample: dict[str, Any], name: str) -> dict[str, Any]:
    matches = [item for item in sample["usecase"]["useCases"] if item["name"] == name]
    if len(matches) != 1:
        raise ValueError(f"{sample['id']}: expected one use case {name!r}, found {len(matches)}")
    return matches[0]


def actor_by_name(sample: dict[str, Any], name: str) -> dict[str, Any]:
    matches = [item for item in sample["usecase"]["actors"] if item["name"] == name]
    if len(matches) != 1:
        raise ValueError(f"{sample['id']}: expected one actor {name!r}, found {len(matches)}")
    return matches[0]


def attr(name: str, type_: str, **extra: Any) -> dict[str, Any]:
    return {"name": name, "type": type_, "visibility": "private", **extra}


def param(name: str, type_: str, **extra: Any) -> dict[str, Any]:
    return {"name": name, "type": type_, **extra}


def method(name: str, return_type: str = "void", params: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {"name": name, "returnType": return_type, "visibility": "public", "params": params or []}


def add_class(
    sample: dict[str, Any],
    name: str,
    *,
    attributes: list[dict[str, Any]] | None = None,
    methods: list[dict[str, Any]] | None = None,
    kind: str = "class",
    literals: list[str] | None = None,
    abstract: bool = False,
) -> dict[str, Any]:
    if any(item["name"] == name for item in sample["class"]["classes"]):
        raise ValueError(f"{sample['id']}: duplicate class {name}")
    item: dict[str, Any] = {
        "id": next_id(sample["class"]["classes"], "c"),
        "name": name,
        "kind": kind,
        "isAbstract": abstract,
        "attributes": attributes or [],
        "methods": methods or [],
    }
    if literals is not None:
        item["literals"] = literals
    sample["class"]["classes"].append(item)
    return item


def remove_class(sample: dict[str, Any], name: str) -> None:
    target = class_by_name(sample, name)
    target_id = target["id"]
    sample["class"]["classes"] = [item for item in sample["class"]["classes"] if item is not target]
    sample["class"]["relations"] = [
        item for item in sample["class"]["relations"] if item["from"] != target_id and item["to"] != target_id
    ]
    sample["class"]["constraints"] = [
        item
        for item in sample["class"]["constraints"]
        if item["target"] != target_id and not str(item["target"]).startswith(target_id + ".")
    ]


def get_attr(classifier: dict[str, Any], name: str) -> dict[str, Any] | None:
    return next((item for item in classifier["attributes"] if item["name"] == name), None)


def ensure_attr(classifier: dict[str, Any], value: dict[str, Any]) -> None:
    current = get_attr(classifier, value["name"])
    if current is None:
        classifier["attributes"].append(value)
    else:
        current.clear()
        current.update(value)


def remove_attr(classifier: dict[str, Any], *names: str) -> None:
    classifier["attributes"] = [item for item in classifier["attributes"] if item["name"] not in set(names)]


def ensure_method(classifier: dict[str, Any], value: dict[str, Any]) -> None:
    current = next((item for item in classifier["methods"] if item["name"] == value["name"]), None)
    if current is None:
        classifier["methods"].append(value)
    else:
        current.clear()
        current.update(value)


def remove_method(classifier: dict[str, Any], *names: str) -> None:
    classifier["methods"] = [item for item in classifier["methods"] if item["name"] not in set(names)]


def add_relation(
    sample: dict[str, Any],
    type_: str,
    from_name: str,
    to_name: str,
    *,
    from_multiplicity: str | None = None,
    to_multiplicity: str | None = None,
    label: str | None = None,
) -> dict[str, Any]:
    relation: dict[str, Any] = {
        "id": next_id(sample["class"]["relations"], "e"),
        "type": type_,
        "from": class_by_name(sample, from_name)["id"],
        "to": class_by_name(sample, to_name)["id"],
    }
    if from_multiplicity is not None:
        relation["fromMultiplicity"] = from_multiplicity
    if to_multiplicity is not None:
        relation["toMultiplicity"] = to_multiplicity
    if label is not None:
        relation["label"] = label
    sample["class"]["relations"].append(relation)
    return relation


def remove_relations(sample: dict[str, Any], predicate: Callable[[dict[str, Any]], bool]) -> None:
    sample["class"]["relations"] = [item for item in sample["class"]["relations"] if not predicate(item)]


def add_constraint(sample: dict[str, Any], target_name: str, category: str, text: str) -> None:
    sample["class"]["constraints"].append(
        {
            "id": next_id(sample["class"]["constraints"], "k"),
            "target": class_by_name(sample, target_name)["id"],
            "category": category,
            "text": text,
        }
    )


def remove_constraints(sample: dict[str, Any], fragments: tuple[str, ...]) -> None:
    sample["class"]["constraints"] = [
        item for item in sample["class"]["constraints"] if not any(fragment in item["text"] for fragment in fragments)
    ]


def add_usecase_relation(
    sample: dict[str, Any],
    type_: str,
    from_name: str,
    to_name: str,
    *,
    condition: str | None = None,
) -> None:
    actors = {item["name"]: item["id"] for item in sample["usecase"]["actors"]}
    usecases = {item["name"]: item["id"] for item in sample["usecase"]["useCases"]}
    relation: dict[str, Any] = {
        "id": next_id(sample["usecase"]["relations"], "r"),
        "type": type_,
        "from": actors.get(from_name, usecases.get(from_name)),
        "to": actors.get(to_name, usecases.get(to_name)),
    }
    if relation["from"] is None or relation["to"] is None:
        raise ValueError(f"{sample['id']}: unknown use-case relation endpoints {from_name!r}, {to_name!r}")
    if condition is not None:
        relation["condition"] = condition
    sample["usecase"]["relations"].append(relation)


def add_usecase(sample: dict[str, Any], name: str, description: str) -> dict[str, Any]:
    if any(item["name"] == name for item in sample["usecase"]["useCases"]):
        raise ValueError(f"{sample['id']}: duplicate use case {name}")
    item = {"id": next_id(sample["usecase"]["useCases"], "uc"), "name": name, "description": description}
    sample["usecase"]["useCases"].append(item)
    return item


def remove_usecase_relations(sample: dict[str, Any], predicate: Callable[[dict[str, Any]], bool]) -> None:
    sample["usecase"]["relations"] = [item for item in sample["usecase"]["relations"] if not predicate(item)]


def remove_usecase(sample: dict[str, Any], name: str) -> None:
    target = usecase_by_name(sample, name)
    target_id = target["id"]
    sample["usecase"]["useCases"] = [item for item in sample["usecase"]["useCases"] if item is not target]
    sample["usecase"]["relations"] = [
        item for item in sample["usecase"]["relations"] if item["from"] != target_id and item["to"] != target_id
    ]
    sample["usecase"]["constraints"] = [
        item
        for item in sample["usecase"]["constraints"]
        if item["target"] != target_id and not str(item["target"]).startswith(target_id + ".")
    ]


def remove_actor(sample: dict[str, Any], name: str) -> None:
    target = actor_by_name(sample, name)
    target_id = target["id"]
    sample["usecase"]["actors"] = [item for item in sample["usecase"]["actors"] if item is not target]
    sample["usecase"]["relations"] = [
        item for item in sample["usecase"]["relations"] if item["from"] != target_id and item["to"] != target_id
    ]


def canonicalize_ids(sample: dict[str, Any]) -> None:
    usecase = sample["usecase"]
    actor_map: dict[str, str] = {}
    for index, item in enumerate(usecase["actors"], start=1):
        actor_map[item["id"]] = f"a{index}"
        item["id"] = f"a{index}"
    uc_map: dict[str, str] = {}
    for index, item in enumerate(usecase["useCases"], start=1):
        uc_map[item["id"]] = f"uc{index}"
        item["id"] = f"uc{index}"
    uc_all = {**actor_map, **uc_map}
    for index, item in enumerate(usecase["relations"], start=1):
        item["id"] = f"r{index}"
        item["from"] = uc_all[item["from"]]
        item["to"] = uc_all[item["to"]]
    for index, item in enumerate(usecase["constraints"], start=1):
        item["id"] = f"k{index}"
        target = str(item["target"])
        if target in uc_map:
            item["target"] = uc_map[target]

    diagram = sample["class"]
    class_map: dict[str, str] = {}
    for index, item in enumerate(diagram["classes"], start=1):
        class_map[item["id"]] = f"c{index}"
        item["id"] = f"c{index}"
    for index, item in enumerate(diagram["relations"], start=1):
        item["id"] = f"e{index}"
        item["from"] = class_map[item["from"]]
        item["to"] = class_map[item["to"]]
    for index, item in enumerate(diagram["constraints"], start=1):
        item["id"] = f"k{index}"
        target = str(item["target"])
        old = target.split(".", 1)[0]
        if old in class_map:
            item["target"] = class_map[old] + target[len(old) :]


def repair_101(sample: dict[str, Any], notes: list[str]) -> None:
    customer = class_by_name(sample, "Customer")
    customer["attributes"].insert(1, attr("name", "String"))
    order = class_by_name(sample, "Order")
    get_attr(order, "status")["type"] = "String"
    remove_class(sample, "OrderStatus")
    cart_item = add_class(sample, "CartItem", attributes=[attr("quantity", "int")])
    order_item = class_by_name(sample, "OrderItem")
    cart = class_by_name(sample, "ShoppingCart")
    product = class_by_name(sample, "Product")
    for relation in sample["class"]["relations"]:
        if relation["from"] == cart["id"] and relation["to"] == order_item["id"]:
            relation["to"] = cart_item["id"]
    add_relation(sample, "association", "CartItem", "Product", from_multiplicity="0..*", to_multiplicity="1", label="product")
    add_constraint(sample, "Customer", "uniqueness", "Customer customerId is unique.")
    add_constraint(sample, "Order", "uniqueness", "Order orderNumber is unique.")
    notes.extend(["separated CartItem from OrderItem to remove dual composition ownership", "restored Customer.name and identifier uniqueness"])


def repair_100(sample: dict[str, Any], notes: list[str]) -> None:
    remove_constraints(sample, ("State changes record automatic timestamps", "Customer cannot modify a Paid Order"))
    notes.append("consolidated duplicate Order transition and authorization constraints")


def repair_102(sample: dict[str, Any], notes: list[str]) -> None:
    cart = class_by_name(sample, "ShoppingCart")
    product = class_by_name(sample, "Product")
    line = add_class(sample, "LineItem", attributes=[attr("quantity", "int"), attr("unitPrice", "decimal")])
    for relation in sample["class"]["relations"]:
        if relation["from"] == cart["id"] and relation["to"] == product["id"]:
            relation.update({"type": "aggregation", "to": line["id"], "fromMultiplicity": "1", "toMultiplicity": "0..*", "label": "items"})
    add_relation(sample, "association", "LineItem", "Product", from_multiplicity="0..*", to_multiplicity="1", label="product")
    add_relation(sample, "aggregation", "Order", "LineItem", from_multiplicity="1", to_multiplicity="1..*", label="purchasedItems")
    ensure_method(cart, method("addProduct", "void", [param("product", "Product"), param("quantity", "int")]))
    add_constraint(sample, "LineItem", "invariant", "Each LineItem has positive quantity and belongs to a ShoppingCart or an Order, never both at the same time.")
    notes.append("added per-product LineItem quantity and stable purchased line items")


def repair_103(sample: dict[str, Any], notes: list[str]) -> None:
    order = class_by_name(sample, "Order")
    payment = class_by_name(sample, "Payment")
    for relation in sample["class"]["relations"]:
        if relation["from"] == order["id"] and relation["to"] == payment["id"]:
            relation["toMultiplicity"] = "0..1"
    remove_constraints(sample, ("Order total is greater than zero",))
    notes.append("made Payment optional until checkout processing and removed its duplicate positive-total precondition")


def repair_109(sample: dict[str, Any], notes: list[str]) -> None:
    account = class_by_name(sample, "Account")
    transaction = class_by_name(sample, "Transaction")
    remove_relations(sample, lambda item: item["from"] == account["id"] and item["to"] == transaction["id"])
    add_relation(sample, "association", "Transaction", "Account", from_multiplicity="0..*", to_multiplicity="1", label="sourceAccount")
    add_relation(sample, "association", "Transaction", "Account", from_multiplicity="0..*", to_multiplicity="1", label="destinationAccount")
    ensure_method(account, method("transferFunds", "Transaction", [param("destination", "Account"), param("amount", "decimal")]))
    notes.append("replaced invalid class dependency with explicit source/destination account associations")


def repair_104(sample: dict[str, Any], notes: list[str]) -> None:
    remove_attr(class_by_name(sample, "User"), "passwordHash")
    remove_attr(class_by_name(sample, "Customer"), "shippingAddress", "paymentMethodVerified")
    administrator = class_by_name(sample, "Administrator")
    report = class_by_name(sample, "SalesReport")
    for relation in sample["class"]["relations"]:
        if relation["from"] == administrator["id"] and relation["to"] == report["id"]:
            relation["fromMultiplicity"] = "1"
            relation["toMultiplicity"] = "0..*"
    remove_constraints(sample, ("Valid ShippingAddress, verified PaymentMethod", "Insufficient stock returns error"))
    sample["usecase"]["constraints"] = [
        item
        for item in sample["usecase"]["constraints"]
        if not item["text"].startswith(("Customer has a valid Shipping Address", "Insufficient stock rejects"))
    ]
    notes.append("fixed SalesReport multiplicities and removed duplicated flattened fields and constraints")


def repair_105(sample: dict[str, Any], notes: list[str]) -> None:
    password = get_attr(class_by_name(sample, "User"), "password")
    if password is not None:
        password["name"] = "passwordHash"
    notes.append("stored a password hash rather than a plaintext password field")


def repair_106(sample: dict[str, Any], notes: list[str]) -> None:
    shipment = class_by_name(sample, "Shipment")
    order = class_by_name(sample, "Order")
    for relation in sample["class"]["relations"]:
        if relation["from"] == shipment["id"] and relation["to"] == order["id"]:
            relation["fromMultiplicity"] = "0..1"
    notes.append("limited an Order to its optional single Shipment before warehouse processing")


def repair_107(sample: dict[str, Any], notes: list[str]) -> None:
    add_usecase_relation(sample, "include", "Checkout and Place Order", "Authorize Transaction")
    remove_constraints(sample, ("SKU is unique, price is non-negative", "Order has at least one item"))
    notes.append("made payment authorization an included checkout step and consolidated repeated invariants")


def repair_108(sample: dict[str, Any], notes: list[str]) -> None:
    add_usecase_relation(sample, "generalization", "Registered User", "Customer")
    add_usecase_relation(sample, "include", "Checkout Order", "Process Payment")
    remove_constraints(sample, ("Subtotal is the sum", "Order ID is unique.", "Only Administrator changes Order"))
    notes.append("modelled Registered User specialization, included payment in checkout, and consolidated duplicate constraints")


def repair_110(sample: dict[str, Any], notes: list[str]) -> None:
    account = class_by_name(sample, "Account")
    transaction = class_by_name(sample, "Transaction")
    ensure_method(account, method("transferFunds", "Transaction", [param("destination", "Account"), param("amount", "decimal")]))
    remove_relations(sample, lambda item: item["from"] == account["id"] and item["to"] == transaction["id"])
    add_relation(sample, "association", "Transaction", "Account", from_multiplicity="0..*", to_multiplicity="1", label="sourceAccount")
    add_relation(sample, "association", "Transaction", "Account", from_multiplicity="0..*", to_multiplicity="1", label="destinationAccount")
    rate = class_by_name(sample, "InterestRateParameter")
    remove_attr(rate, "status")
    ensure_attr(rate, attr("isEffective", "boolean"))
    ensure_method(rate, method("approveChange", "void", [param("seniorManagerSignature", "String")]))
    notes.append("realized source/destination transfer behavior and represented approved interest-rate activation explicitly")


def repair_111(sample: dict[str, Any], notes: list[str]) -> None:
    usecase = sample["usecase"]
    names = {item["id"]: item["name"] for item in usecase["useCases"]}
    remove_usecase_relations(
        sample,
        lambda item: names.get(item["to"]) in {"Validate Transfer", "Record Audit Event"},
    )
    add_usecase_relation(sample, "include", "Transfer Funds", "Validate Transfer")
    add_usecase_relation(sample, "include", "Open Savings Account", "Record Audit Event")
    add_usecase_relation(sample, "extend", "Record Audit Event", "Transfer Funds", condition="transfer is rejected")
    customer = class_by_name(sample, "Customer")
    ensure_method(
        customer,
        method("transfer", "Transaction", [param("source", "CustomerAccount"), param("destination", "CustomerAccount"), param("amount", "decimal")]),
    )
    ensure_method(
        customer,
        method("openSavingsAccount", "SavingsAccount", [param("initialDeposit", "decimal"), param("tellerCredentials", "String")]),
    )
    remove_attr(class_by_name(sample, "SavingsAccount"), "interestRate")
    remove_attr(class_by_name(sample, "CheckingAccount"), "transactionFee")
    transaction = class_by_name(sample, "Transaction")
    ensure_attr(transaction, attr("fee", "decimal"))
    add_relation(sample, "association", "Transaction", "CustomerAccount", from_multiplicity="0..*", to_multiplicity="1", label="sourceAccount")
    add_relation(sample, "association", "Transaction", "CustomerAccount", from_multiplicity="0..*", to_multiplicity="1", label="destinationAccount")
    notes.append("converted internal validation/audit actions to includes/extensions and completed transfer/account-opening behavior")


def repair_112(sample: dict[str, Any], notes: list[str]) -> None:
    account = class_by_name(sample, "Account")
    remove_attr(account, "overdraftProtection")
    ensure_attr(account, attr("dailyTransferLimit", "decimal"))
    ensure_attr(account, attr("dailyWithdrawalLimit", "decimal"))
    ensure_attr(account, attr("fixedTransferFee", "decimal"))
    ensure_method(account, method("transferTo", "TransactionRecord", [param("destination", "Account"), param("amount", "decimal")]))
    transaction = class_by_name(sample, "TransactionRecord")
    ensure_attr(transaction, attr("transactionId", "String"))
    remove_relations(sample, lambda item: item["from"] == account["id"] and item["to"] == transaction["id"])
    add_relation(sample, "association", "TransactionRecord", "Account", from_multiplicity="0..*", to_multiplicity="1", label="sourceAccount")
    add_relation(sample, "association", "TransactionRecord", "Account", from_multiplicity="0..*", to_multiplicity="1", label="destinationAccount")
    remove_constraints(sample, ("Balance remains non-negative unless its OverdraftProtection",))
    add_constraint(sample, "Account", "precondition", "A transfer amount plus fixedTransferFee must fit the balance and dailyTransferLimit; a withdrawal must fit dailyWithdrawalLimit.")
    notes.append("removed duplicate overdraft flag, added transaction identity, limits, fee, and explicit transfer endpoints")


def repair_113(sample: dict[str, Any], notes: list[str]) -> None:
    remove_attr(class_by_name(sample, "User"), "email", "passwordHash")
    ensure_method(class_by_name(sample, "Account"), method("close", "void"))
    ensure_method(
        class_by_name(sample, "Account"),
        method("getTransactionHistory", "List<Transaction>", [param("from", "Date"), param("to", "Date")]),
    )
    ensure_method(class_by_name(sample, "Customer"), method("verifyIdentity", "void"))
    notes.append("removed unsupported login fields and realized account-closing, statement, and identity-verification behavior")


def repair_114(sample: dict[str, Any], notes: list[str]) -> None:
    names = {item["id"]: item["name"] for item in sample["usecase"]["useCases"]}
    remove_usecase_relations(sample, lambda item: names.get(item["to"]) == "Audit Account Status Change")
    add_usecase_relation(sample, "include", "Freeze Account", "Audit Account Status Change")
    for constraint in sample["class"]["constraints"]:
        if constraint["text"].startswith("CustomerID is unique and credit score"):
            constraint["category"] = "precondition"
            constraint["text"] = "Opening a Savings Account requires the Customer credit score to meet the minimum threshold."
    remove_constraints(sample, ("Freeze records AdministratorID",))
    account = class_by_name(sample, "Account")
    transaction = class_by_name(sample, "Transaction")
    remove_relations(sample, lambda item: item["from"] == account["id"] and item["to"] == transaction["id"])
    add_relation(sample, "association", "Transaction", "Account", from_multiplicity="0..*", to_multiplicity="0..1", label="sourceAccount")
    add_relation(sample, "association", "Transaction", "Account", from_multiplicity="0..*", to_multiplicity="1", label="targetAccount")
    add_relation(sample, "composition", "Account", "AuditLog", from_multiplicity="1", to_multiplicity="0..*", label="statusChanges")
    notes.append("made freeze auditing an included step, added transaction endpoints/audit ownership, and removed repeated constraints")


def repair_115(sample: dict[str, Any], notes: list[str]) -> None:
    remove_class(sample, "FraudDetectionEngine")
    savings = class_by_name(sample, "SavingsAccount")
    accrued = get_attr(savings, "accruedInterest")
    if accrued is not None:
        accrued["isDerived"] = True
    add_constraint(sample, "SavingsAccount", "derivation", "SavingsAccount.accruedInterest is projected from the applicable InterestRateSchedule.")
    add_relation(sample, "association", "SavingsAccount", "InterestRateSchedule", from_multiplicity="0..*", to_multiplicity="1", label="rateSchedule")
    remove_attr(class_by_name(sample, "FundsTransfer"), "sourceAccountNumber", "destinationAccountNumber")
    names = {item["id"]: item["name"] for item in sample["usecase"]["useCases"]}
    remove_usecase_relations(sample, lambda item: names.get(item["to"]) == "Recalculate Accrued Interest")
    add_usecase_relation(sample, "include", "Define Interest Rate Schedule", "Recalculate Accrued Interest")
    notes.append("removed external fraud engine class, linked derived interest to its schedule, and included recalculation")


def repair_116(sample: dict[str, Any], notes: list[str]) -> None:
    account = class_by_name(sample, "Account")
    remove_attr(account, "type")
    remove_class(sample, "AccountType")
    remove_attr(class_by_name(sample, "SavingsAccount"), "interestRate")
    remove_attr(class_by_name(sample, "CreditAccount"), "creditLimit")
    transaction = class_by_name(sample, "Transaction")
    ensure_attr(transaction, attr("status", "TransactionStatus"))
    add_class(sample, "TransactionStatus", kind="enum", literals=["PENDING", "COMPLETED", "DENIED"])
    remove_relations(sample, lambda item: item["from"] == account["id"] and item["to"] == transaction["id"])
    add_relation(sample, "association", "Transaction", "Account", from_multiplicity="0..*", to_multiplicity="1", label="sourceAccount")
    add_relation(sample, "association", "Transaction", "Account", from_multiplicity="0..*", to_multiplicity="1", label="destinationAccount")
    add_relation(sample, "dependency", "Transaction", "TransactionStatus")
    ensure_method(account, method("transferTo", "Transaction", [param("destination", "Account"), param("amount", "decimal")]))
    notes.append("removed subtype-duplicating account type and inventions, then added transfer endpoints and pending transaction state")


def repair_117(sample: dict[str, Any], notes: list[str]) -> None:
    usecase = sample["usecase"]
    names = {item["id"]: item["name"] for item in usecase["useCases"]}
    remove_usecase_relations(
        sample,
        lambda item: names.get(item["to"])
        in {
            "Validate Customer Identity",
            "Verify Minimum Initial Deposit",
            "Open Savings Account",
            "Record Ledger Transaction",
            "Request High Value Withdrawal",
            "Block Frozen Account Activity",
            "Audit Account Freeze",
        },
    )
    add_usecase_relation(sample, "include", "Submit Savings Account Application", "Validate Customer Identity")
    add_usecase_relation(sample, "include", "Submit Savings Account Application", "Verify Minimum Initial Deposit")
    add_usecase_relation(sample, "include", "Submit Savings Account Application", "Open Savings Account")
    add_usecase_relation(sample, "include", "Transfer Funds", "Record Ledger Transaction")
    add_usecase_relation(sample, "include", "Freeze Suspicious Account", "Block Frozen Account Activity")
    add_usecase_relation(sample, "include", "Freeze Suspicious Account", "Audit Account Freeze")
    add_usecase_relation(sample, "association", "Bank Teller", "Request High Value Withdrawal")
    # High-value withdrawal authorization is a Bank Manager goal, not a customer-only step.
    manager = next((item for item in usecase["actors"] if item["name"] == "Bank Manager"), None)
    if manager is not None:
        target = usecase_by_name(sample, "Authorize High Value Withdrawal")["id"]
        if not any(item["from"] == manager["id"] and item["to"] == target for item in usecase["relations"]):
            add_usecase_relation(sample, "association", "Bank Manager", "Authorize High Value Withdrawal")
    add_usecase_relation(sample, "include", "Request High Value Withdrawal", "Authorize High Value Withdrawal")
    remove_actor(sample, "Automated Clearing House")
    remove_class(sample, "ACHSettlement")
    remove_class(sample, "ATMWithdrawal")
    remove_attr(class_by_name(sample, "CheckingAccount"), "atmEnabled")
    notes.extend(["converted account-opening/ledger/block/audit behavior to included use cases and restored Teller withdrawal ownership", "removed unused ACH actor plus unsupported ACHSettlement, ATMWithdrawal and atmEnabled domain inventions"])


def repair_118(sample: dict[str, Any], notes: list[str]) -> None:
    appointment = class_by_name(sample, "Appointment")
    get_attr(appointment, "status")["type"] = "String"
    remove_class(sample, "AppointmentStatus")
    practitioner = class_by_name(sample, "Practitioner")
    remove_attr(practitioner, "shiftStart", "shiftEnd", "assignedRoom")
    add_class(
        sample,
        "PractitionerShift",
        attributes=[attr("shiftId", "String"), attr("startsAt", "DateTime"), attr("endsAt", "DateTime"), attr("clinicRoom", "String")],
    )
    add_relation(sample, "composition", "Practitioner", "PractitionerShift", from_multiplicity="1", to_multiplicity="0..*", label="shifts")
    add_relation(sample, "association", "Appointment", "PractitionerShift", from_multiplicity="0..*", to_multiplicity="1", label="approvedShift")
    add_constraint(sample, "PractitionerShift", "uniqueness", "A Practitioner cannot have overlapping shifts in different Clinic Rooms.")
    notes.append("replaced flattened shift fields with PractitionerShift and linked appointment approval to it")


def repair_119(sample: dict[str, Any], notes: list[str]) -> None:
    patient = actor_by_name(sample, "Patient")
    register = usecase_by_name(sample, "Register Patient")
    remove_usecase_relations(sample, lambda item: item["from"] == patient["id"] and item["to"] == register["id"])
    add_usecase_relation(sample, "include", "Complete Consultation", "Record Diagnosis")
    remove_method(class_by_name(sample, "Patient"), "register")
    for constraint in sample["class"]["constraints"]:
        if constraint["text"].startswith("The dateOfBirth and governmentId"):
            constraint["text"] = "The dob and idNumber combination must be unique."
    notes.append("removed Patient ownership/behavior for receptionist registration, linked diagnosis to consultation, and aligned constraint names")


def repair_120(sample: dict[str, Any], notes: list[str]) -> None:
    get_attr(class_by_name(sample, "Appointment"), "status")["type"] = "String"
    remove_class(sample, "AppointmentStatus")
    record = class_by_name(sample, "MedicalRecord")
    remove_attr(record, "lastAccessedAt", "lastAccessedBy")
    add_class(
        sample,
        "AccessLog",
        attributes=[attr("accessedAt", "DateTime"), attr("accessorId", "String")],
    )
    add_relation(sample, "composition", "MedicalRecord", "AccessLog", from_multiplicity="1", to_multiplicity="0..*", label="accessLogs")
    for constraint in sample["class"]["constraints"]:
        if constraint["text"].startswith("Every access sets"):
            constraint["target"] = class_by_name(sample, "AccessLog")["id"]
            constraint["text"] = "Every MedicalRecord access creates a distinct AccessLog with accessedAt and accessorId."
    add_usecase(sample, "Complete Appointment", "Mark a finished consultation Appointment as Completed.")
    add_usecase_relation(sample, "association", "Doctor", "Complete Appointment")
    notes.append("replaced last-access fields with an append-only AccessLog and added the Doctor completion goal")


def repair_121(sample: dict[str, Any], notes: list[str]) -> None:
    staff = class_by_name(sample, "Staff")
    remove_attr(staff, "role")
    remove_class(sample, "RoleType")
    add_class(sample, "Person", attributes=[], abstract=True)
    add_relation(sample, "inheritance", "Patient", "Person")
    add_relation(sample, "inheritance", "Staff", "Person")
    account = class_by_name(sample, "UserAccount")
    person = class_by_name(sample, "Person")
    patient = class_by_name(sample, "Patient")
    remove_relations(
        sample,
        lambda item: item["to"] == account["id"] and item["from"] in {patient["id"], staff["id"]},
    )
    add_relation(sample, "association", "Person", "UserAccount", from_multiplicity="1", to_multiplicity="1", label="account")
    for constraint in sample["class"]["constraints"]:
        if constraint["text"].startswith("National Insurance Number and email"):
            constraint["text"] = "National Insurance Number is unique and the contact email must be valid."
    notes.append("introduced a common Person account owner, removed duplicate role state, and corrected email validation semantics")


def repair_122(sample: dict[str, Any], notes: list[str]) -> None:
    practitioner = class_by_name(sample, "Practitioner")
    remove_attr(practitioner, "department")
    consultation = class_by_name(sample, "Consultation")
    ensure_attr(consultation, attr("type", "ConsultationType"))
    add_class(sample, "ConsultationType", kind="enum", literals=["GENERAL", "SPECIALIST", "FOLLOW_UP"])
    add_relation(sample, "dependency", "Consultation", "ConsultationType")
    admin = class_by_name(sample, "ClinicAdministrator")
    ensure_method(admin, method("verifyPatientIdentity"))
    ensure_method(admin, method("assignPractitionerShift"))
    ensure_method(admin, method("generateInvoice", "Invoice", [param("appointment", "Appointment")]))
    ensure_method(class_by_name(sample, "Patient"), method("viewMedicalHistory", "List<Consultation>"))
    for constraint in sample["class"]["constraints"]:
        if constraint["text"].startswith("An Invoice cannot"):
            constraint["text"] = "An Invoice is based on the completed Consultation.type and cannot be generated for a Cancelled or NoShow Appointment."
    notes.append("added consultation type for billing, removed duplicate department data, and realized administrator/history behavior")


def repair_123(sample: dict[str, Any], notes: list[str]) -> None:
    remove_attr(class_by_name(sample, "Doctor"), "specialty")
    remove_attr(class_by_name(sample, "Receptionist"), "deskNumber")
    remove_attr(class_by_name(sample, "Administrator"), "adminLevel")
    remove_method(class_by_name(sample, "Prescription"), "validateDosage")
    add_relation(sample, "composition", "DoctorSchedule", "TimeSlot", from_multiplicity="1", to_multiplicity="0..*", label="timeSlots")
    for classifier in ("Doctor", "Receptionist", "Administrator"):
        for constraint in sample["class"]["constraints"]:
            if constraint["target"] == class_by_name(sample, classifier)["id"] and "Username is globally unique" in constraint["text"]:
                constraint["text"] = f"{classifier}.username is unique across all staff profiles."
    notes.append("linked schedules to time slots and removed unsupported staff details and prescription behavior")


def repair_124(sample: dict[str, Any], notes: list[str]) -> None:
    names = {item["id"]: item["name"] for item in sample["usecase"]["useCases"]}
    remove_usecase_relations(
        sample,
        lambda item: names.get(item["to"]) in {"Record Medical History Audit", "Handle Medication Alert"},
    )
    for source in ("Record Clinical Observation", "Enter Clinical Diagnosis", "Finalize Prescription"):
        add_usecase_relation(sample, "include", source, "Record Medical History Audit")
    add_usecase_relation(sample, "extend", "Handle Medication Alert", "Finalize Prescription", condition="a drug conflict is detected")
    for classifier, fields in (
        ("Doctor", ("specialty", "licenseNo")),
        ("Receptionist", ("deskNo",)),
        ("Administrator", ("adminLevel",)),
    ):
        remove_attr(class_by_name(sample, classifier), *fields)
    staff = class_by_name(sample, "Staff")
    remove_attr(staff, "role")
    remove_class(sample, "StaffRole")
    prescription = class_by_name(sample, "Prescription")
    alert = class_by_name(sample, "MedicationAlert")
    remove_relations(sample, lambda item: item["from"] == prescription["id"] and item["to"] == alert["id"])
    add_relation(sample, "composition", "AllergyProfile", "MedicationAlert", from_multiplicity="1", to_multiplicity="0..*", label="medicationAlerts")
    for constraint in sample["class"]["constraints"]:
        if constraint["text"].startswith("National Health ID and verified email"):
            constraint["text"] = "National Health ID is unique and email must be verified."
    notes.append("converted audit/alert system behavior to include/extend, removed invented staff fields, and re-owned unsaved alerts")


def repair_125(sample: dict[str, Any], notes: list[str]) -> None:
    for classifier, fields in (
        ("Doctor", ("medicalLicense",)),
        ("Nurse", ("nursingLicense",)),
        ("Receptionist", ("deskCode",)),
        ("Administrator", ("adminCode",)),
    ):
        remove_attr(class_by_name(sample, classifier), *fields)
    remove_attr(class_by_name(sample, "Staff"), "role")
    remove_class(sample, "RoleType")
    ensure_method(
        class_by_name(sample, "Administrator"),
        method("assignRole", "void", [param("staff", "Staff"), param("role", "String")]),
    )
    add_relation(sample, "association", "Prescription", "Patient", from_multiplicity="0..*", to_multiplicity="1", label="patient")
    invoice_status = class_by_name(sample, "InvoiceStatus")
    invoice_status["literals"] = [value for value in invoice_status.get("literals", []) if value != "PENDING"]
    for constraint in sample["class"]["constraints"]:
        if "Denied InsuranceClaim" in constraint["text"]:
            constraint["text"] = "A valid Payment changes Unpaid to Paid; a Denied InsuranceClaim changes Unpaid to Overdue."
    notes.append("removed unsupported staff fields and duplicate role state, linked Prescription to Patient, and resolved Invoice state inconsistency")


def repair_126(sample: dict[str, Any], notes: list[str]) -> None:
    appointment = class_by_name(sample, "Appointment")
    encounter = class_by_name(sample, "Encounter")
    for relation in sample["class"]["relations"]:
        if relation["from"] == appointment["id"] and relation["to"] == encounter["id"]:
            relation["type"] = "association"
            relation["label"] = "encounter"
    notes.append("removed dual composition ownership of Encounter while preserving Appointment linkage")


def repair_127(sample: dict[str, Any], notes: list[str]) -> None:
    course = class_by_name(sample, "Course")
    get_attr(course, "status")["type"] = "String"
    remove_class(sample, "CourseStatus")
    assessment = class_by_name(sample, "Assessment")
    remove_attr(assessment, "score")
    result = add_class(sample, "AssessmentResult", attributes=[attr("resultId", "String"), attr("score", "decimal"), attr("completedAt", "DateTime")])
    add_relation(sample, "association", "AssessmentResult", "Assessment", from_multiplicity="0..*", to_multiplicity="1", label="assessment")
    add_relation(sample, "composition", "Enrollment", "AssessmentResult", from_multiplicity="1", to_multiplicity="0..*", label="results")
    remove_constraints(sample, ("Completion records score",))
    add_constraint(sample, "AssessmentResult", "postcondition", "Completing an Assessment records its score for the Student Enrollment and updates Enrollment progress.")
    notes.append("moved per-student assessment score from shared Assessment to AssessmentResult")


def repair_128(sample: dict[str, Any], notes: list[str]) -> None:
    assignment = class_by_name(sample, "Assignment")
    submission = class_by_name(sample, "Submission")
    remove_attr(assignment, "status")
    remove_method(assignment, "submit", "grade")
    ensure_attr(submission, attr("status", "String"))
    ensure_method(submission, method("submit", "void", [param("fileName", "String")]))
    ensure_method(submission, method("grade", "void", [param("score", "decimal")]))
    add_relation(sample, "association", "User", "Submission", from_multiplicity="1", to_multiplicity="0..*", label="studentSubmissions")
    user = class_by_name(sample, "User")
    transcript = class_by_name(sample, "Transcript")
    for relation in sample["class"]["relations"]:
        if relation["from"] == user["id"] and relation["to"] == transcript["id"]:
            relation["toMultiplicity"] = "0..1"
    notes.append("moved per-student submission state/grade behavior off shared Assignment, linked Students, and made Transcript role-optional")


def repair_129(sample: dict[str, Any], notes: list[str]) -> None:
    assessment = class_by_name(sample, "Assessment")
    remove_attr(assessment, "status", "requiredAnswered", "score")
    remove_method(assessment, "submit")
    attempt = add_class(
        sample,
        "AssessmentAttempt",
        attributes=[attr("attemptId", "String"), attr("status", "String"), attr("answeredRequired", "boolean"), attr("score", "decimal"), attr("submittedAt", "DateTime")],
        methods=[method("submit")],
    )
    enrollment = class_by_name(sample, "Enrollment")
    remove_relations(sample, lambda item: item["from"] == enrollment["id"] and item["to"] == assessment["id"])
    add_relation(sample, "composition", "Enrollment", "AssessmentAttempt", from_multiplicity="1", to_multiplicity="0..*", label="assessmentAttempts")
    add_relation(sample, "association", "AssessmentAttempt", "Assessment", from_multiplicity="0..*", to_multiplicity="1", label="assessment")
    user = class_by_name(sample, "User")
    remove_attr(user, "roleChangedAt")
    add_class(sample, "RoleChangeLog", attributes=[attr("changeId", "String"), attr("changedAt", "DateTime"), attr("oldRole", "String"), attr("newRole", "String")])
    add_relation(sample, "composition", "User", "RoleChangeLog", from_multiplicity="1", to_multiplicity="0..*", label="roleChanges")
    for constraint in sample["class"]["constraints"]:
        if constraint["text"].startswith("Role changes set roleChangedAt"):
            constraint["target"] = class_by_name(sample, "RoleChangeLog")["id"]
            constraint["text"] = "Every role change creates a RoleChangeLog with changedAt, oldRole, and newRole."
    notes.extend(["moved assessment progress/score to per-enrollment AssessmentAttempt", "replaced last role-change timestamp and stale constraint with RoleChangeLog history"])


def repair_130(sample: dict[str, Any], notes: list[str]) -> None:
    class_by_name(sample, "UserAccount")["isAbstract"] = True
    add_relation(sample, "association", "Student", "Submission", from_multiplicity="1", to_multiplicity="0..*", label="submissions")
    notes.append("linked each Submission to its Student and made UserAccount an abstract specialization root")


def repair_131(sample: dict[str, Any], notes: list[str]) -> None:
    add_relation(sample, "association", "User", "Submission", from_multiplicity="1", to_multiplicity="0..*", label="studentSubmissions")
    get_attr(class_by_name(sample, "Submission"), "status")["type"] = "SubmissionStatus"
    add_class(sample, "SubmissionStatus", kind="enum", literals=["DRAFT", "SUBMITTED", "GRADED"])
    add_relation(sample, "dependency", "Submission", "SubmissionStatus")
    notes.append("linked Submission/Grade records to the Student user and typed the submission lifecycle")


def repair_132(sample: dict[str, Any], notes: list[str]) -> None:
    assignment = class_by_name(sample, "Assignment")
    remove_attr(assignment, "submittedAt")
    add_relation(sample, "association", "Student", "Assignment", from_multiplicity="1", to_multiplicity="0..*", label="assignedWork")
    notes.append("removed duplicated submittedAt and linked student-specific Assignment records to Student")


def repair_133(sample: dict[str, Any], notes: list[str]) -> None:
    quiz = class_by_name(sample, "Quiz")
    remove_attr(quiz, "score")
    attempt = add_class(sample, "QuizAttempt", attributes=[attr("attemptId", "String"), attr("score", "decimal"), attr("completedAt", "DateTime")], methods=[method("grade")])
    gradebook = class_by_name(sample, "Gradebook")
    remove_relations(sample, lambda item: item["from"] == gradebook["id"] and item["to"] == quiz["id"])
    add_relation(sample, "composition", "Gradebook", "QuizAttempt", from_multiplicity="1", to_multiplicity="0..*", label="quizAttempts")
    add_relation(sample, "association", "QuizAttempt", "Quiz", from_multiplicity="0..*", to_multiplicity="1", label="quiz")
    notes.append("moved per-student quiz score from shared Quiz into Gradebook-owned QuizAttempt")


def repair_134(sample: dict[str, Any], notes: list[str]) -> None:
    course = class_by_name(sample, "Course")
    enrollment = class_by_name(sample, "Enrollment")
    remove_attr(course, "completed")
    remove_method(course, "allMandatoryContentPassed")
    ensure_attr(enrollment, attr("completed", "boolean", isDerived=True))
    add_constraint(sample, "Enrollment", "derivation", "Enrollment.completed is true when that Student has passed all mandatory Course content.")
    add_relation(sample, "association", "Student", "AssignmentSubmission", from_multiplicity="1", to_multiplicity="0..*", label="submissions")
    add_relation(sample, "association", "User", "ForumPost", from_multiplicity="1", to_multiplicity="0..*", label="authoredPosts")
    notes.append("moved completion to Enrollment and added missing Student submission/forum authorship")


def repair_135(sample: dict[str, Any], notes: list[str]) -> None:
    add_relation(sample, "association", "Student", "Submission", from_multiplicity="1", to_multiplicity="0..*", label="submissions")
    usecase = sample["usecase"]
    names = {item["id"]: item["name"] for item in usecase["useCases"]}
    actors = {item["id"]: item["name"] for item in usecase["actors"]}
    remove_usecase_relations(sample, lambda item: names.get(item["to"]) == "Notify Failed Enrollment")
    add_usecase_relation(sample, "extend", "Notify Failed Enrollment", "Process Enrollment Payment", condition="payment fails")
    add_usecase_relation(sample, "extend", "Override Assignment Deadline", "Grade Submission", condition="deadline has passed and Instructor grants an exception")
    notes.append("linked submissions to Students and modelled failure/override behavior as extend relations")


def repair_136(sample: dict[str, Any], notes: list[str]) -> None:
    shipment = class_by_name(sample, "Shipment")
    task = class_by_name(sample, "DeliveryTask")
    vehicle = class_by_name(sample, "Vehicle")
    remove_attr(shipment, "customerId")
    remove_attr(vehicle, "activeTaskId")
    for relation in sample["class"]["relations"]:
        if relation["from"] == shipment["id"] and relation["to"] == task["id"]:
            relation["toMultiplicity"] = "0..1"
    notes.append("made DeliveryTask optional before dispatch and removed duplicated foreign-key attributes")


def repair_137(sample: dict[str, Any], notes: list[str]) -> None:
    remove_attr(class_by_name(sample, "Shipment"), "senderDetails")
    driver = class_by_name(sample, "Driver")
    remove_method(driver, "updateShipment")
    ensure_method(driver, method("recordPickup", "void", [param("shipment", "Shipment")]))
    ensure_method(driver, method("recordDelivery", "void", [param("shipment", "Shipment")]))
    ensure_method(driver, method("recordDeliveryFailure", "void", [param("shipment", "Shipment")]))
    notes.append("removed duplicated sender details and replaced generic updateShipment with the three stated Driver transitions")


def repair_138(sample: dict[str, Any], notes: list[str]) -> None:
    failure_reason = get_attr(class_by_name(sample, "DeliveryTask"), "failureReason")
    if failure_reason is not None:
        failure_reason["isNullable"] = True
    notes.append("made failureReason optional except when the task enters Failed state")


def repair_139(sample: dict[str, Any], notes: list[str]) -> None:
    customer = class_by_name(sample, "Customer")
    remove_attr(customer, "authenticated")
    add_relation(sample, "association", "DeliveryTask", "Package", from_multiplicity="1..*", to_multiplicity="1", label="package")
    notes.append("linked delivery tasks to packages and removed transient authentication session state")


def repair_140(sample: dict[str, Any], notes: list[str]) -> None:
    ensure_method(class_by_name(sample, "Shipment"), method("rescheduleDelivery", "void"))
    notes.append("realized the dispatcher rescheduling behavior on Shipment")


def repair_141(sample: dict[str, Any], notes: list[str]) -> None:
    shipment = class_by_name(sample, "Shipment")
    package = class_by_name(sample, "Package")
    for relation in sample["class"]["relations"]:
        if relation["from"] == shipment["id"] and relation["to"] == package["id"]:
            relation["toMultiplicity"] = "0..*"
        if relation["from"] == shipment["id"] and relation["to"] == class_by_name(sample, "Route")["id"]:
            relation["type"] = "association"
            relation["label"] = "route"
    notes.append("allowed Packages to exist before assignment and made Route an associated plan rather than a Shipment-owned part")


def repair_142(sample: dict[str, Any], notes: list[str]) -> None:
    shipper = actor_by_name(sample, "Shipper")
    validation = usecase_by_name(sample, "Validate Destination Service Area")
    remove_usecase_relations(sample, lambda item: item["from"] == shipper["id"] and item["to"] == validation["id"])
    add_usecase_relation(sample, "include", "Submit Shipment Order", "Validate Destination Service Area")
    order = class_by_name(sample, "ShipmentOrder")
    vehicle = class_by_name(sample, "Vehicle")
    route = class_by_name(sample, "Route")
    shipment = class_by_name(sample, "Shipment")
    for relation in sample["class"]["relations"]:
        if relation["from"] == order["id"] and relation["to"] == vehicle["id"]:
            relation["toMultiplicity"] = "0..1"
        if relation["from"] == route["id"] and relation["to"] == shipment["id"]:
            relation["fromMultiplicity"] = "0..1"
    notes.append("made service-area validation an included step and vehicle/route assignments optional before dispatch")


def repair_143(sample: dict[str, Any], notes: list[str]) -> None:
    package = class_by_name(sample, "Package")
    label = class_by_name(sample, "ShippingLabel")
    shipment = class_by_name(sample, "Shipment")
    payment = class_by_name(sample, "PaymentTransaction")
    for relation in sample["class"]["relations"]:
        if relation["from"] == package["id"] and relation["to"] == label["id"]:
            relation["toMultiplicity"] = "0..1"
        if relation["from"] == shipment["id"] and relation["to"] == payment["id"]:
            relation["toMultiplicity"] = "0..1"
    ensure_method(shipment, method("receiveAtWarehouse", "void"))
    notes.append("made PaymentTransaction/ShippingLabel lifecycle-optional and realized warehouse receipt on Shipment")


def repair_144(sample: dict[str, Any], notes: list[str]) -> None:
    names = {item["id"]: item["name"] for item in sample["usecase"]["useCases"]}
    remove_usecase_relations(
        sample,
        lambda item: names.get(item["to"]) in {"Flag Heavy Load", "Notify No Available Driver", "Reject Late Cancellation"},
    )
    add_usecase_relation(sample, "extend", "Flag Heavy Load", "Create Shipment", condition="Weight exceeds 50kg")
    add_usecase_relation(sample, "extend", "Notify No Available Driver", "Assign Driver and Vehicle", condition="no Driver is available")
    add_usecase_relation(sample, "extend", "Reject Late Cancellation", "Cancel Shipment", condition="Shipment is OutForDelivery")
    remove_usecase(sample, "Plan Delivery Route")
    shipment = class_by_name(sample, "Shipment")
    get_attr(shipment, "status")["type"] = "ShipmentStatus"
    add_class(sample, "ShipmentStatus", kind="enum", literals=["PENDING", "SCHEDULED", "OUT_FOR_DELIVERY", "CANCELLED"])
    add_relation(sample, "dependency", "Shipment", "ShipmentStatus")
    remove_attr(class_by_name(sample, "Driver"), "activeShipmentId")
    notes.append("converted three system reactions to extensions, removed invented route planning, and typed Shipment status")


def repair_145(sample: dict[str, Any], notes: list[str]) -> None:
    operator = actor_by_name(sample, "Plant Operator")
    alert_uc = usecase_by_name(sample, "Generate Threshold Alert")
    remove_usecase_relations(sample, lambda item: item["from"] == operator["id"] and item["to"] == alert_uc["id"])
    add_usecase_relation(sample, "extend", "Generate Threshold Alert", "Process Sensor Data", condition="reading exceeds threshold")
    usecase_by_name(sample, "View Real Time Telemetry")["name"] = "View Telemetry and Active Alerts"
    add_class(
        sample,
        "CommunicationError",
        attributes=[attr("errorId", "String"), attr("receivedSensorId", "String"), attr("occurredAt", "DateTime")],
    )
    notes.append("made threshold alert generation conditional system behavior and modelled rejected-packet CommunicationError")


def repair_146(sample: dict[str, Any], notes: list[str]) -> None:
    asset = class_by_name(sample, "Asset")
    remove_attr(asset, "threshold")
    ensure_attr(asset, attr("temperatureThreshold", "double"))
    ensure_attr(asset, attr("vibrationThreshold", "double"))
    ensure_attr(asset, attr("pressureThreshold", "double"))
    alert = class_by_name(sample, "Alert")
    ensure_attr(alert, attr("previousAssetState", "AssetState"))
    ensure_attr(alert, attr("newAssetState", "AssetState"))
    ensure_attr(alert, attr("stateChangedAt", "DateTime"))
    add_relation(sample, "dependency", "Alert", "AssetState")
    notes.append("split thresholds by telemetry metric and made alerts preserve reportable asset-state transitions")


def repair_147(sample: dict[str, Any], notes: list[str]) -> None:
    remove_attr(class_by_name(sample, "Threshold"), "sensorId")
    notes.append("removed Threshold.sensorId duplicated by Sensor composition")


def repair_148(sample: dict[str, Any], notes: list[str]) -> None:
    sensor_actor = actor_by_name(sample, "Automated Sensor")
    evaluate = usecase_by_name(sample, "Evaluate Asset Threshold")
    technician = actor_by_name(sample, "Maintenance Technician")
    notify = usecase_by_name(sample, "Notify Threshold Breach")
    remove_usecase_relations(
        sample,
        lambda item: (item["from"] == sensor_actor["id"] and item["to"] == evaluate["id"])
        or (item["from"] == technician["id"] and item["to"] == notify["id"]),
    )
    add_usecase_relation(sample, "include", "Transmit Telemetry Data", "Evaluate Asset Threshold")
    add_usecase_relation(sample, "extend", "Notify Threshold Breach", "Evaluate Asset Threshold", condition="value exceeds Threshold")
    telemetry = class_by_name(sample, "TelemetryData")
    error = class_by_name(sample, "ConnectionError")
    remove_attr(telemetry, "sensorId", "deviceId")
    remove_relations(sample, lambda item: item["from"] == telemetry["id"] and item["to"] == error["id"])
    add_relation(sample, "association", "TelemetryData", "Device", from_multiplicity="0..*", to_multiplicity="1", label="device")
    user = class_by_name(sample, "User")
    remove_attr(user, "assignedAssetId")
    add_relation(sample, "association", "User", "Asset", from_multiplicity="0..*", to_multiplicity="0..*", label="assignedAssets")
    for constraint in sample["class"]["constraints"]:
        if constraint["text"].startswith("Timestamp is unique"):
            constraint["text"] = "Timestamp is unique; stored TelemetryData has exactly one Sensor and one registered Device."
    notes.append("made threshold evaluation/notification internal behavior and separated accepted telemetry from unknown-device errors")


def repair_149(sample: dict[str, Any], notes: list[str]) -> None:
    packet = class_by_name(sample, "TelemetryPacket")
    remove_attr(packet, "deviceId")
    add_relation(sample, "association", "CommunicationError", "Asset", from_multiplicity="0..*", to_multiplicity="0..1", label="recognizedAsset")
    remove_relations(sample, lambda item: item["from"] == packet["id"] and item["to"] == class_by_name(sample, "CommunicationError")["id"])
    add_constraint(sample, "SensorNode", "uniqueness", "SensorNode sensorId is unique within its Asset.")
    notes.append("detached errors from rejected packets, made their recognized Asset optional for unknown IDs, and removed packet device identity")


REPAIRS: dict[str, Callable[[dict[str, Any], list[str]], None]] = {
    "sample_100": repair_100,
    "sample_101": repair_101,
    "sample_102": repair_102,
    "sample_103": repair_103,
    "sample_104": repair_104,
    "sample_105": repair_105,
    "sample_106": repair_106,
    "sample_107": repair_107,
    "sample_108": repair_108,
    "sample_109": repair_109,
    "sample_110": repair_110,
    "sample_111": repair_111,
    "sample_112": repair_112,
    "sample_113": repair_113,
    "sample_114": repair_114,
    "sample_115": repair_115,
    "sample_116": repair_116,
    "sample_117": repair_117,
    "sample_118": repair_118,
    "sample_119": repair_119,
    "sample_120": repair_120,
    "sample_121": repair_121,
    "sample_122": repair_122,
    "sample_123": repair_123,
    "sample_124": repair_124,
    "sample_125": repair_125,
    "sample_126": repair_126,
    "sample_127": repair_127,
    "sample_128": repair_128,
    "sample_129": repair_129,
    "sample_130": repair_130,
    "sample_131": repair_131,
    "sample_132": repair_132,
    "sample_133": repair_133,
    "sample_134": repair_134,
    "sample_135": repair_135,
    "sample_136": repair_136,
    "sample_137": repair_137,
    "sample_138": repair_138,
    "sample_139": repair_139,
    "sample_140": repair_140,
    "sample_141": repair_141,
    "sample_142": repair_142,
    "sample_143": repair_143,
    "sample_144": repair_144,
    "sample_145": repair_145,
    "sample_146": repair_146,
    "sample_147": repair_147,
    "sample_148": repair_148,
    "sample_149": repair_149,
}

DOMAIN_IDS = {
    "e-commerce": "ecommerce",
    "retail banking": "banking",
    "healthcare clinic": "healthcare",
    "online education": "education",
    "logistics and delivery": "logistics",
    "industrial IoT monitoring": "iot",
}


def build() -> tuple[dict[str, bytes], dict[str, Any]]:
    candidates, source_manifest_hash = load_candidates(SOURCE)
    files: dict[str, bytes] = {}
    rows: list[dict[str, Any]] = []
    ledger: list[dict[str, Any]] = []
    for source, source_hash in candidates:
        sample = copy.deepcopy(source)
        notes: list[str] = []
        repair = REPAIRS.get(sample["id"])
        if repair is not None:
            repair(sample, notes)
        normalized_domain = DOMAIN_IDS.get(sample["domain"], sample["domain"])
        if normalized_domain != sample["domain"]:
            sample["domain"] = normalized_domain
            notes.append("normalized domain metadata to taxonomy id")
        canonicalize_ids(sample)
        # Canonical schema/lint/render-source gates are part of generation, not
        # deferred to a later verifier.
        try:
            usecase = parse_diagram(stable(sample["usecase"]), "usecase", normalize_ids=False).value
            class_diagram = parse_diagram(stable(sample["class"]), "class", normalize_ids=False).value
        except Exception as exc:
            errors = getattr(exc, "errors", None)
            raise RuntimeError(f"{sample['id']}: repaired diagram validation failed: {errors}") from exc
        sample["usecase"] = usecase
        sample["class"] = class_diagram
        try:
            canonical = validate_sample(sample)
        except Exception as exc:
            errors = getattr(exc, "errors", None)
            raise RuntimeError(f"{sample['id']}: repaired sample validation failed: {errors}") from exc
        if canonical["requirements"] != source["requirements"]:
            raise ValueError(f"{sample['id']}: immutable requirements changed")
        payload = stable(canonical, pretty=True).encode("utf-8")
        target_hash = sha_bytes(payload)
        relative = f"accepted/{sample['id']}.json"
        files[relative] = payload
        rows.append(
            {
                "sampleId": sample["id"],
                "path": relative,
                "sha256": target_hash,
                "sourceSha256": source_hash,
                "producer": "codex-agent-curated-repair-v2",
            }
        )
        ledger.append(
            {
                "sampleId": sample["id"],
                "sourceDataset": "candidate-v1",
                "sourceSha256": source_hash,
                "targetSha256": target_hash,
                "requirementsSha256": sha_text(source["requirements"]),
                "reviewer": "codex",
                "repairPolicyVersion": REPAIR_POLICY_VERSION,
                "changed": source_hash != target_hash,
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
        "status": "candidate-v2-pending-independent-review-judge-dedup-human-approval",
        "lineage": "agent-curated repairs from candidate-v1; not represented as teacher-generated output",
        "samples": rows,
    }
    files["manifest.json"] = stable(manifest, pretty=True).encode("utf-8")
    files["repair_ledger.jsonl"] = "".join(stable(row) + "\n" for row in ledger).encode("utf-8")
    summary = {
        "sourceCount": len(candidates),
        "changed": sum(bool(row["changed"]) for row in ledger),
        "unchanged": sum(not row["changed"] for row in ledger),
        "sourceManifestSha256": source_manifest_hash,
        "manifestSha256": sha_bytes(files["manifest.json"]),
        "ledgerSha256": sha_bytes(files["repair_ledger.jsonl"]),
    }
    files["report.md"] = (
        "# Reviewed candidate v2 repair report\n\n"
        f"- Source candidates: {summary['sourceCount']}\n"
        f"- Changed/unchanged: {summary['changed']}/{summary['unchanged']}\n"
        "- Requirements changed: 0\n"
        "- Provenance: explicit source/target hashes and repair notes in `repair_ledger.jsonl`\n"
        "- Status: pending independent semantic review, judge, dedup and human approval\n"
    ).encode("utf-8")
    return files, summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    files, summary = build()
    if args.check:
        drift = [relative for relative, payload in files.items() if not (OUTPUT / relative).is_file() or (OUTPUT / relative).read_bytes() != payload]
        if drift:
            raise SystemExit("repair check drift: " + ", ".join(drift))
        extras = sorted(
            str(path.relative_to(OUTPUT)).replace("\\", "/")
            for path in (OUTPUT / "accepted").glob("*.json")
            if str(path.relative_to(OUTPUT)).replace("\\", "/") not in files
        )
        if extras:
            raise SystemExit("repair check extra files: " + ", ".join(extras))
        print("repair-v2 check: OK " + stable(summary))
        return 0
    for relative, payload in files.items():
        target = OUTPUT / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(target.suffix + ".tmp")
        temporary.write_bytes(payload)
        os.replace(temporary, target)
    print("repair-v2: OK " + stable(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

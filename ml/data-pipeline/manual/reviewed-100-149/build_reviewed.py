"""Build reviewed sample_100..117 and a hash manifest for all 50 candidates.

The source API pilots and manual batches are immutable evidence. Reviewed
artifacts are written to this directory with explicit external provenance.
"""

from __future__ import annotations

import copy
import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any


HERE = Path(__file__).resolve().parent
ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT / "ml/schema"), str(ROOT / "ml/data-pipeline")]

from pipeline.config import load_taxonomy  # noqa: E402
from pipeline.generator import seeds  # noqa: E402
from pipeline.validation import parse_diagram, validate_sample  # noqa: E402

import helpers as h  # noqa: E402

# This evidence was generated with diagram prompt 1.0.0; keep its job ids stable across prompt bumps.
V0_PROMPT_VERSION = "1.0.0"


def a(name: str, type_: str, nullable: bool = False) -> dict[str, Any]:
    return h.attr(name, type_, nullable=nullable)


def m(name: str, result: str, *params: tuple[str, str]) -> dict[str, Any]:
    return h.method(name, result, *params)


def c(name: str, attrs: list[dict[str, Any]], methods: list[dict[str, Any]], abstract: bool = False) -> dict[str, Any]:
    value = h.classifier(name, attrs, methods)
    value["isAbstract"] = abstract
    return value


def e(name: str, literals: list[str]) -> dict[str, Any]:
    return h.classifier(name, [], [], kind="enum", literals=literals)


def r(left: str, right: str, type_: str, label: str | None = None, lm: str | None = None, rm: str | None = None) -> dict[str, Any]:
    return h.relation(left, right, type_, label, lm, rm)


def U(system: str, actors: list[tuple[str, str]], cases: list[tuple[str, str]], links: list[tuple[str, str]], rules: list[tuple[str, str, str]]) -> dict[str, Any]:
    value = {
        "schemaVersion": "1.2",
        "system": {"name": system},
        "actors": [h.actor(name, kind) for name, kind in actors],
        "useCases": [h.usecase(name, description) for name, description in cases],
        "relations": [h.uc_relation(left, right) for left, right in links],
        "constraints": [h.constraint(target, category, text) for target, category, text in rules],
    }
    h.canonicalize_usecase(value)
    return value


def C(classes: list[dict[str, Any]], relations: list[dict[str, Any]], rules: list[tuple[str, str, str]]) -> dict[str, Any]:
    value = {
        "schemaVersion": "1.2",
        "classes": classes,
        "relations": relations,
        "constraints": [h.constraint(target, category, text) for target, category, text in rules],
    }
    h.canonicalize_class(value)
    return value


PRIMARY = "primary"
SECONDARY = "secondary"


def compact_sha(value: Any) -> str:
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def add_uc_rules(diagram: dict[str, Any], rules: list[tuple[str, str, str]]) -> None:
    h.names_for_usecase_relations(diagram)
    diagram["constraints"].extend(h.constraint(*rule) for rule in rules)
    h.canonicalize_usecase(diagram)


def edit_class(
    diagram: dict[str, Any],
    *,
    classes: list[dict[str, Any]] = [],
    relations: list[dict[str, Any]] = [],
    rules: list[tuple[str, str, str]] = [],
) -> None:
    h.names_for_class_relations(diagram)
    diagram["classes"].extend(classes)
    diagram["relations"].extend(relations)
    diagram["constraints"].extend(h.constraint(*rule) for rule in rules)
    h.canonicalize_class(diagram)


def add_methods(diagram: dict[str, Any], values: dict[str, list[dict[str, Any]]]) -> None:
    for item in diagram["classes"]:
        if item["name"] in values:
            h.set_methods(item, *values[item["name"]])


def repair_100(sample: dict[str, Any]) -> None:
    sample["usecase"] = U("E-commerce System", [("Customer", PRIMARY), ("Administrator", PRIMARY), ("Payment Gateway", SECONDARY)], [
        ("Browse Catalog and Manage Cart", "Customer browses Products and adds an in-stock quantity to a Shopping Cart."),
        ("Place Order", "Customer converts a non-empty Shopping Cart into an Order."),
        ("Process Payment", "Payment Gateway authorizes or declines the Order payment."),
        ("Manage Product Catalog", "Administrator adds Products and updates stock levels."),
        ("Ship Order", "Administrator marks a paid Order shipped after warehouse dispatch."),
    ], [("Customer", "Browse Catalog and Manage Cart"), ("Customer", "Place Order"), ("Payment Gateway", "Process Payment"), ("Administrator", "Manage Product Catalog"), ("Administrator", "Ship Order")], [
        ("Browse Catalog and Manage Cart", "precondition", "Requested Product stock quantity is greater than zero."),
        ("Place Order", "precondition", "Shopping Cart is not empty."),
        ("Place Order", "derivation", "Order total is the sum of each OrderItem unit price multiplied by quantity."),
        ("Place Order", "postcondition", "Submission changes Order Pending to AwaitingPayment and records a timestamp."),
        ("Process Payment", "postcondition", "Success changes Order to Paid, decrements Product stock, and records a timestamp."),
        ("Process Payment", "postcondition", "Decline changes Order to PaymentFailed and notifies Customer to retry."),
        ("Manage Product Catalog", "authorization", "Only Administrator adds Products or changes stock."),
        ("Manage Product Catalog", "uniqueness", "Product SKU is globally unique."),
        ("Ship Order", "precondition", "Order state is Paid and the physical package has left the warehouse."),
        ("Ship Order", "authorization", "Only Administrator may mark an Order Shipped."),
        ("Place Order", "authorization", "Customer cannot modify an Order after it reaches Paid."),
    ])
    add_uc_rules(sample["usecase"], [])
    edit_class(sample["class"], rules=[
        ("ShoppingCart", "precondition", "Cart is non-empty before conversion to Order."),
        ("Order", "postcondition", "Payment success sets Paid and decrements stock; decline sets PaymentFailed and notifies Customer."),
        ("Order", "invariant", "State changes record automatic timestamps; Shipped requires Paid."),
        ("Order", "authorization", "Customer cannot modify a Paid Order and only Administrator marks it Shipped."),
    ])


def repair_101(sample: dict[str, Any]) -> None:
    sample["usecase"] = U("E-commerce System", [("Customer", PRIMARY), ("Administrator", PRIMARY)], [
        ("Browse Catalog and Manage Cart", "Customer browses Products and manages available quantities in a Shopping Cart."),
        ("Place and Pay Order", "Customer supplies shipping and payment data and submits an Order."),
        ("Track Order", "Customer views current Order fulfillment status."),
        ("Manage Products and Inventory", "Administrator maintains Product data and stock."),
        ("Fulfill or Cancel Order", "Administrator ships paid Orders or cancels unavailable processing Orders and refunds them."),
    ], [("Customer", "Browse Catalog and Manage Cart"), ("Customer", "Place and Pay Order"), ("Customer", "Track Order"), ("Administrator", "Manage Products and Inventory"), ("Administrator", "Fulfill or Cancel Order")], [
        ("Browse Catalog and Manage Cart", "precondition", "Requested quantity is positive and no greater than Inventory availability; otherwise return Insufficient Stock."),
        ("Place and Pay Order", "postcondition", "Order starts PendingPayment; authorization changes it to Paid and decrements Inventory."),
        ("Manage Products and Inventory", "uniqueness", "Product name is unique and non-empty."),
        ("Manage Products and Inventory", "postcondition", "Complete required Product data changes Draft to Active."),
        ("Fulfill or Cancel Order", "precondition", "Only Paid Orders may be marked Shipped."),
        ("Fulfill or Cancel Order", "postcondition", "Dispatch records Shipped timestamp; unavailable Product changes Order to Cancelled and triggers refund."),
    ])
    sample["class"] = C([
        c("Customer", [a("customerId", "String"), a("email", "String"), a("shippingAddress", "String")], [m("placeOrder", "Order", ("cart", "ShoppingCart"))]),
        c("Product", [a("productId", "String"), a("name", "String"), a("description", "String"), a("price", "decimal"), a("state", "String")], [m("activate", "void")]),
        c("Inventory", [a("inventoryId", "String"), a("stockQuantity", "int")], [m("reserve", "boolean", ("quantity", "int")), m("decrement", "void", ("quantity", "int"))]),
        c("ShoppingCart", [a("cartId", "String")], [m("addItem", "void", ("product", "Product"), ("quantity", "int"))]),
        c("Order", [a("orderNumber", "String"), a("totalAmount", "decimal"), a("status", "OrderStatus"), a("shippedAt", "DateTime", True)], [m("markPaid", "void"), m("ship", "void"), m("cancelAndRefund", "void")]),
        c("OrderItem", [a("quantity", "int"), a("unitPrice", "decimal")], []),
        e("OrderStatus", ["PENDING_PAYMENT", "PAID", "SHIPPED", "CANCELLED"]),
    ], [
        r("Customer", "ShoppingCart", "composition", "cart", "1", "1"), r("ShoppingCart", "OrderItem", "composition", "items", "1", "0..*"),
        r("OrderItem", "Product", "association", "product", "0..*", "1"), r("Product", "Inventory", "composition", "inventory", "1", "1"),
        r("Customer", "Order", "association", "orders", "1", "0..*"), r("Order", "OrderItem", "composition", "items", "1", "1..*"), r("Order", "OrderStatus", "dependency"),
    ], [
        ("Product", "uniqueness", "Product name is unique and non-empty; complete data changes Draft to Active."),
        ("Inventory", "precondition", "Requested quantity is positive and does not exceed stock; otherwise return Insufficient Stock."),
        ("Order", "postcondition", "Successful payment changes PendingPayment to Paid and decrements Inventory."),
        ("Order", "postcondition", "Dispatch changes Paid to Shipped and records timestamp; unavailable Product changes processing Order to Cancelled and triggers refund."),
    ])


def repair_102(sample: dict[str, Any]) -> None:
    add_uc_rules(sample["usecase"], [
        ("Process Payment", "postcondition", "Decline changes Order to PaymentFailed and prompts retry; success changes it to Paid and clears ShoppingCart."),
        ("Update Product Availability", "postcondition", "Every stock change is logged with timestamp and Warehouse Manager ID."),
    ])
    edit_class(sample["class"], rules=[
        ("StockLog", "invariant", "Every stock update records timestamp and Warehouse Manager ID."),
        ("Order", "postcondition", "Successful payment clears the ShoppingCart; decline preserves it and prompts retry."),
    ])


def repair_103(sample: dict[str, Any]) -> None:
    add_uc_rules(sample["usecase"], [
        ("Process Payment", "precondition", "Order total is greater than zero."),
        ("Process Payment", "postcondition", "Gateway failure leaves Order Pending and notifies Customer; success sets Paid and immediately decrements stock."),
        ("Manage Product Catalog", "postcondition", "Every Product price update records timestamp in PriceChangeLog."),
        ("View Order History", "authorization", "Only the owning Customer and Store Manager may view an Order history."),
    ])
    edit_class(sample["class"], classes=[c("PriceChangeLog", [a("changeId", "String"), a("oldPrice", "decimal"), a("newPrice", "decimal"), a("changedAt", "DateTime")], [])], relations=[r("Product", "PriceChangeLog", "composition", "priceChanges", "1", "0..*")], rules=[
        ("Payment", "precondition", "Order total is greater than zero."),
        ("Payment", "postcondition", "Failure leaves Order Pending and notifies Customer; success sets Paid and decrements stock immediately."),
        ("PriceChangeLog", "invariant", "Every Product price update records a timestamp."),
        ("Order", "authorization", "Only owning Customer and Store Manager view its history."),
    ])


def repair_104(sample: dict[str, Any]) -> None:
    add_uc_rules(sample["usecase"], [
        ("Place Order", "precondition", "Customer has a valid Shipping Address, a verified Payment Method, and sufficient stock."),
        ("Place Order", "postcondition", "Insufficient stock rejects the transaction with Insufficient Stock and keeps Order Cancelled."),
        ("Fulfill Order", "postcondition", "Paid changes to Shipped and decrements Product stock."),
        ("Process Return", "postcondition", "Returned status increments stock for returned Products."),
    ])
    edit_class(sample["class"], classes=[
        c("ShippingAddress", [a("addressId", "String"), a("line", "String"), a("valid", "boolean")], []),
        c("PaymentMethod", [a("paymentMethodId", "String"), a("verified", "boolean")], []),
    ], relations=[r("Customer", "ShippingAddress", "composition", "shippingAddresses", "1", "1..*"), r("Customer", "PaymentMethod", "composition", "paymentMethods", "1", "1..*")], rules=[
        ("Order", "precondition", "Valid ShippingAddress, verified PaymentMethod, and sufficient Product stock are required."),
        ("Order", "postcondition", "Insufficient stock returns error and keeps Order Cancelled; shipping decrements stock and return increments it."),
    ])


def repair_105(sample: dict[str, Any]) -> None:
    add_uc_rules(sample["usecase"], [
        ("Process Payment", "postcondition", "Decline changes Order to PaymentFailed, leaves Cart items, and prompts a different payment method."),
        ("Update Order Fulfillment Status", "invariant", "Allowed sequence is Pending, Paid, Shipped, Delivered; Pending cannot jump to Shipped."),
    ])
    edit_class(sample["class"], rules=[
        ("Payment", "postcondition", "Decline sets Order PaymentFailed, preserves ShoppingCart, and prompts Customer to retry."),
        ("Product", "precondition", "Every selected Product has stock greater than zero before Order creation."),
        ("Order", "authorization", "Only Administrator modifies fulfillment status."),
    ])


def repair_106(sample: dict[str, Any]) -> None:
    add_uc_rules(sample["usecase"], [
        ("Checkout Order", "precondition", "Cart total is positive and every LineItem is in stock; otherwise Stock Insufficiency prevents creation."),
        ("Apply Coupon", "precondition", "Coupon code is unique and expiration date is valid; expired coupon is rejected and Customer notified."),
        ("Manage Shipping", "postcondition", "Delivery changes Shipment to Delivered and Order to Completed; failure changes Order to Returned and triggers refund."),
    ])
    edit_class(sample["class"], classes=[c("CustomerProfile", [a("profileId", "String"), a("verified", "boolean")], [])], relations=[r("User", "CustomerProfile", "composition", "profile", "1", "1")], rules=[
        ("Order", "precondition", "Total is positive and all LineItems are in stock; Stock Insufficiency prevents creation."),
        ("DiscountCoupon", "uniqueness", "Coupon code is unique and expired coupons are rejected with Customer notification."),
        ("Shipment", "postcondition", "Delivery sets Shipment Delivered and Order Completed; failure sets Order Returned and triggers refund."),
    ])


def repair_107(sample: dict[str, Any]) -> None:
    sample["usecase"] = U("E-commerce System", [("Customer", PRIMARY), ("Administrator", PRIMARY), ("Warehouse Staff", PRIMARY), ("Payment Gateway", SECONDARY)], [
        ("Register Account", "Customer registers with unique email and valid password."), ("Browse Product Catalog", "Customer browses by category or search term."),
        ("View Product Details", "Customer views price, description, and stock."), ("Manage Shopping Cart", "Customer adds, changes, or removes Cart items."),
        ("Checkout and Place Order", "Customer supplies address and payment method and places an Order."), ("Track Order Status", "Customer follows Paid through Delivered."),
        ("Cancel Pending Order", "Customer cancels only a Pending Order."), ("Authenticate Administrator", "Administrator signs in with role-based access."),
        ("Manage Product Catalog", "Administrator maintains Product, Category, and Brand."), ("Manage User Accounts", "Administrator manages users and order history."),
        ("Generate Sales Reports", "Administrator reports completed transactions."), ("View Pending Shipments", "Warehouse Staff views processing queue."),
        ("Dispatch Order", "Warehouse Staff changes Processing to Shipped."), ("Update Inventory Levels", "Warehouse Staff records newly arrived stock."),
        ("Authorize Transaction", "Payment Gateway returns success or failure."),
    ], [("Customer", "Register Account"), ("Customer", "Browse Product Catalog"), ("Customer", "View Product Details"), ("Customer", "Manage Shopping Cart"), ("Customer", "Checkout and Place Order"), ("Customer", "Track Order Status"), ("Customer", "Cancel Pending Order"), ("Administrator", "Authenticate Administrator"), ("Administrator", "Manage Product Catalog"), ("Administrator", "Manage User Accounts"), ("Administrator", "Generate Sales Reports"), ("Warehouse Staff", "View Pending Shipments"), ("Warehouse Staff", "Dispatch Order"), ("Warehouse Staff", "Update Inventory Levels"), ("Payment Gateway", "Authorize Transaction")], [
        ("Register Account", "uniqueness", "Email is unique and password is valid."), ("Manage Product Catalog", "uniqueness", "SKU is unique and Product price is non-negative."),
        ("Manage Shopping Cart", "precondition", "Requested stock exists and Product stock never falls below zero; otherwise return Out of Stock."),
        ("Checkout and Place Order", "precondition", "Order has at least one Product, total does not exceed Customer credit limit, and address has postal code and country."),
        ("Authorize Transaction", "postcondition", "Success changes Pending to Paid and immediately decrements stock; decline sets PaymentFailed and prompts retry."),
        ("Track Order Status", "invariant", "Paid proceeds through Processing and Shipped to Delivered."), ("Cancel Pending Order", "precondition", "Order status is Pending."),
        ("Dispatch Order", "authorization", "Only Warehouse Staff changes Processing to Shipped."),
    ])
    add_methods(sample["class"], {
        "Product": [m("adjustStock", "void", ("quantity", "int"))], "Cart": [m("addItem", "void", ("product", "Product"), ("quantity", "int")), m("removeItem", "void", ("product", "Product"))],
        "Order": [m("place", "void"), m("transitionTo", "void", ("status", "OrderStatus")), m("cancel", "void")], "Payment": [m("authorize", "boolean")],
    })
    edit_class(sample["class"], rules=[
        ("Product", "uniqueness", "SKU is unique, price is non-negative, and stock cannot fall below zero."), ("Order", "precondition", "Order has at least one item, total is within credit limit, and ShippingAddress is valid."),
        ("Order", "invariant", "Allowed states are Pending, Paid, Processing, Shipped, Delivered, PaymentFailed, or Cancelled."), ("Payment", "postcondition", "Success sets Paid and decrements stock; decline sets PaymentFailed and prompts retry."),
    ])


def repair_108(sample: dict[str, Any]) -> None:
    sample["usecase"] = U("E-commerce System", [("Customer", PRIMARY), ("Registered User", PRIMARY), ("Administrator", PRIMARY), ("Warehouse Staff", PRIMARY)], [
        ("Browse Product Catalog", "Customer browses categorized Products."), ("View Product Details", "Customer views description, price, stock, and Unavailable state."),
        ("Register Account", "User registers with a unique email."), ("Manage Profile", "Registered User updates profile information."),
        ("Manage Shopping Cart", "Registered User maintains Cart items and sees derived subtotal."), ("Checkout Order", "Logged-in User checks a complete address and creates Order."),
        ("Process Payment", "System records successful or failed payment."), ("Process Shipment", "Warehouse Staff ships paid Order and decrements stock."),
        ("Manage Inventory", "Administrator adds, updates, or deletes Products."), ("Manage Users", "Administrator deactivates user accounts."),
        ("Issue Refund", "Administrator refunds an Order."), ("Track Order", "Customer views status and estimated delivery date."),
    ], [("Customer", "Browse Product Catalog"), ("Customer", "View Product Details"), ("Registered User", "Register Account"), ("Registered User", "Manage Profile"), ("Registered User", "Manage Shopping Cart"), ("Registered User", "Checkout Order"), ("Registered User", "Process Payment"), ("Warehouse Staff", "Process Shipment"), ("Administrator", "Manage Inventory"), ("Administrator", "Manage Users"), ("Administrator", "Issue Refund"), ("Customer", "Track Order")], [
        ("Register Account", "uniqueness", "Email address is unique."), ("Manage Shopping Cart", "derivation", "Subtotal is the sum of CartItem quantity multiplied by unit price."),
        ("Checkout Order", "precondition", "User is logged in and ShippingAddress is complete."), ("Checkout Order", "uniqueness", "Order ID is unique."),
        ("Process Payment", "postcondition", "Success changes Pending to Paid; insufficient funds changes PaymentFailed and prompts retry."),
        ("Process Shipment", "precondition", "Order status is Paid."), ("Process Shipment", "postcondition", "Paid changes to Shipped and Product stock is decremented by ordered quantity."),
        ("Issue Refund", "authorization", "Only Administrator issues a refund, changing Order to Refunded."),
    ])
    edit_class(sample["class"], rules=[
        ("Cart", "derivation", "Subtotal is the sum of CartItem quantity multiplied by unit price."), ("Order", "uniqueness", "Order ID is unique."),
        ("Payment", "postcondition", "Success sets Paid; insufficient funds sets PaymentFailed and prompts retry."), ("Shipment", "postcondition", "Shipping a Paid Order decrements Product stock and sets Shipped."),
        ("Order", "authorization", "Only Administrator changes Order to Refunded."),
    ])


def repair_109(sample: dict[str, Any]) -> None:
    add_uc_rules(sample["usecase"], [
        ("Fund Transfer", "postcondition", "Insufficient balance plus overdraft returns Transaction Denied and logs a failed Transaction."),
        ("Fund Transfer", "invariant", "Debit and credit balance updates are atomic."),
        ("Request Credit Limit Increase", "postcondition", "Denial preserves CreditLimit and records the denial; approval updates it."),
    ])
    edit_class(sample["class"], rules=[
        ("Transaction", "uniqueness", "TransactionID is unique."), ("Transaction", "postcondition", "Insufficient funds creates a failed record; successful debit and credit are atomic before Completed."),
        ("CreditLimit", "authorization", "Only BankManager approves a limit change; denial preserves the limit and is logged."),
    ])


def repair_110(sample: dict[str, Any]) -> None:
    h.names_for_usecase_relations(sample["usecase"])
    sample["usecase"]["relations"].append(h.uc_relation("Senior Manager", "Authorize Interest Rate Changes"))
    sample["usecase"]["constraints"].extend(h.constraint(*rule) for rule in [
        ("Perform Funds Transfer", "postcondition", "Success atomically decreases source and increases destination; insufficient balance returns Insufficient Funds."),
        ("Process Cash Deposit", "postcondition", "Valid active Account completes Transaction and increases balance; unknown Account returns Record Not Found without a transaction."),
        ("Manage User Access", "uniqueness", "Teller User Credentials are unique."),
    ])
    h.canonicalize_usecase(sample["usecase"])
    h.add_attrs(h.cls(sample["class"], "Account"), a("accountType", "String"))
    edit_class(sample["class"], rules=[
        ("Transaction", "invariant", "Unique Transaction ID, timestamp, and total amount are always recorded."),
        ("Transaction", "postcondition", "Unknown Account returns Record Not Found; insufficient transfer returns Insufficient Funds; success updates both balances."),
        ("UserCredentials", "uniqueness", "Each Teller has unique credentials."),
    ])


def repair_111(sample: dict[str, Any]) -> None:
    sample["usecase"] = U("Retail Banking System", [("Customer", PRIMARY), ("Bank Teller", PRIMARY), ("System Administrator", PRIMARY)], [
        ("Transfer Funds", "Customer transfers funds between their own Accounts."), ("Open Savings Account", "Bank Teller opens an active Savings Account."),
        ("Freeze Account", "Administrator freezes an Account."), ("Validate Transfer", "System checks ownership, state, balance, and fee."),
        ("Record Audit Event", "System records account creation, failed transfer, and frozen-account attempts."),
    ], [("Customer", "Transfer Funds"), ("Bank Teller", "Open Savings Account"), ("System Administrator", "Freeze Account"), ("Customer", "Validate Transfer"), ("System Administrator", "Record Audit Event")], [
        ("Transfer Funds", "precondition", "Both Accounts belong to the same Customer and source covers amount plus fixed fee."),
        ("Transfer Funds", "postcondition", "Success updates both balances and changes Transaction Pending to Completed."),
        ("Validate Transfer", "postcondition", "Insufficient balance rejects transfer, logs Failed Transaction, and notifies Customer."),
        ("Open Savings Account", "precondition", "Unique Customer ID exists and initial deposit is supplied."),
        ("Open Savings Account", "postcondition", "Unique Account Number is created Active and Teller credentials are audited."),
        ("Freeze Account", "authorization", "Only System Administrator changes Active to Frozen."),
        ("Freeze Account", "postcondition", "Frozen Account rejects all outgoing Transactions and logs High Severity audit events."),
    ])
    sample["class"] = C([
        c("Customer", [a("customerId", "String")], [m("transfer", "Transaction", ("source", "CustomerAccount"), ("destination", "CustomerAccount"), ("amount", "decimal"))]),
        c("CustomerAccount", [a("accountNumber", "String"), a("balance", "decimal"), a("status", "AccountStatus")], [m("freeze", "void")], True),
        c("SavingsAccount", [a("interestRate", "decimal")], []), c("CheckingAccount", [a("transactionFee", "decimal")], []),
        c("Transaction", [a("transactionId", "String"), a("amount", "decimal"), a("status", "String")], [m("complete", "void"), m("fail", "void")]),
        c("AuditLog", [a("auditId", "String"), a("severity", "String"), a("createdAt", "DateTime"), a("actorCredentials", "String")], [m("record", "void")]),
        e("AccountStatus", ["ACTIVE", "FROZEN"]),
    ], [
        r("SavingsAccount", "CustomerAccount", "inheritance"), r("CheckingAccount", "CustomerAccount", "inheritance"), r("Customer", "CustomerAccount", "association", "accounts", "1", "1..*"),
        r("CustomerAccount", "Transaction", "association", "transactions", "1", "0..*"), r("Transaction", "AuditLog", "association", "auditEvents", "0..*", "0..*"), r("CustomerAccount", "AccountStatus", "dependency"),
    ], [
        ("Customer", "uniqueness", "CustomerID is unique."), ("CustomerAccount", "uniqueness", "Account Number is unique and each Account belongs to one Customer."),
        ("Transaction", "precondition", "Both Accounts belong to the same Customer, source is Active, and balance covers amount plus fee."),
        ("Transaction", "postcondition", "Success updates balances and completes; failure is audited and notifies Customer."),
        ("AuditLog", "invariant", "Account creation records Teller credentials; Frozen outgoing attempts record High Severity."),
    ])


def repair_112(sample: dict[str, Any]) -> None:
    add_uc_rules(sample["usecase"], [
        ("Transfer Funds", "postcondition", "Frozen or closed destination sends Transfer Failure and restores source balance."),
        ("Authorize Transfer", "precondition", "Transfer above daily limit changes Account Active to Pending and requires Teller authorization."),
        ("Withdraw Funds", "postcondition", "Withdrawal above daily limit is denied and logs Limit Exceeded."),
        ("Apply for Loan", "postcondition", "Sufficient score changes Applied to Active and creates RepaymentSchedule; otherwise changes to Rejected."),
    ])
    edit_class(sample["class"], classes=[
        c("UserSession", [a("sessionId", "String"), a("authenticated", "boolean")], []), c("RepaymentSchedule", [a("scheduleId", "String"), a("installmentCount", "int")], []),
        c("TransferFailureNotification", [a("notificationId", "String"), a("reason", "String")], [m("send", "void")]), c("OverdraftProtection", [a("protectionId", "String"), a("enabled", "boolean")], []),
    ], relations=[
        r("Customer", "UserSession", "composition", "sessions", "1", "0..*"), r("Loan", "RepaymentSchedule", "composition", "repaymentSchedule", "1", "0..1"),
        r("Account", "TransferFailureNotification", "composition", "failureNotifications", "1", "0..*"), r("Account", "OverdraftProtection", "composition", "overdraftProtection", "1", "0..1"),
    ], rules=[
        ("UserSession", "authorization", "Account and Loan changes require a valid authenticated Customer or Teller session."),
        ("Account", "invariant", "Balance remains non-negative unless its OverdraftProtection is enabled."),
        ("TransactionRecord", "postcondition", "Frozen or closed destination restores source balance and sends TransferFailureNotification; limit breach logs Limit Exceeded."),
        ("Loan", "postcondition", "Approval activates Loan and creates RepaymentSchedule; insufficient credit score rejects it."),
    ])


def repair_113(sample: dict[str, Any]) -> None:
    add_uc_rules(sample["usecase"], [
        ("Deposit Funds", "postcondition", "Positive deposit increases balance and changes Transaction Initiated to Completed."),
        ("Transfer Funds", "postcondition", "Insufficient cleared funds returns Insufficient Funds and rejects transfer."),
        ("Process Withdrawal", "postcondition", "Approved withdrawal decreases balance and completes; excess limit is declined."),
        ("Close Account", "postcondition", "Non-zero balance blocks closure with Balance Mismatch."),
        ("Audit Logs", "invariant", "Every Account and Transaction update records timestamp, Actor ID, previous value, and new value."),
    ])
    edit_class(sample["class"], rules=[
        ("Transaction", "postcondition", "Positive deposit and approved withdrawal update balance and complete; insufficient or over-limit operations are declined."),
        ("Account", "postcondition", "Non-zero balance blocks closure with Balance Mismatch."),
        ("AuditLog", "invariant", "Every Account and Transaction state change records timestamp, Actor ID, previous value, and new value."),
    ])


def repair_114(sample: dict[str, Any]) -> None:
    sample["usecase"] = U("Retail Banking System", [("Customer", PRIMARY), ("Bank Teller", PRIMARY), ("System Administrator", PRIMARY)], [
        ("Open Savings Account", "Customer requests a Savings Account."), ("Verify Customer Identity", "Teller verifies identity and activates Account."),
        ("Transfer Funds", "Customer transfers a positive available amount atomically."), ("Process Cash Deposit", "Authorized Teller deposits cash."),
        ("Freeze Account", "Administrator freezes a suspicious Account."), ("Audit Account Status Change", "System records administrator and timestamp."),
    ], [("Customer", "Open Savings Account"), ("Bank Teller", "Verify Customer Identity"), ("Customer", "Transfer Funds"), ("Bank Teller", "Process Cash Deposit"), ("System Administrator", "Freeze Account"), ("System Administrator", "Audit Account Status Change")], [
        ("Open Savings Account", "uniqueness", "CustomerID is unique and credit score meets minimum threshold."),
        ("Open Savings Account", "postcondition", "New Savings Account starts PendingVerification."),
        ("Verify Customer Identity", "postcondition", "Successful Teller verification changes PendingVerification to Active."),
        ("Transfer Funds", "precondition", "Source is Active and amount is positive and no greater than available balance."),
        ("Transfer Funds", "postcondition", "Success atomically debits source and credits destination; insufficient funds returns error."),
        ("Process Cash Deposit", "authorization", "A valid TellerID is required and AccountNumber must exist."),
        ("Process Cash Deposit", "postcondition", "Success creates Completed Transaction and immediately increases balance."),
        ("Freeze Account", "authorization", "Admin privilege is required."),
        ("Freeze Account", "postcondition", "Frozen blocks outgoing transfers and withdrawals and records AdministratorID and timestamp."),
    ])
    edit_class(sample["class"], classes=[c("SavingsAccount", [a("minimumCreditScore", "int")], [])], relations=[r("SavingsAccount", "Account", "inheritance")], rules=[
        ("Customer", "uniqueness", "CustomerID is unique and credit score meets minimum requirement for opening."),
        ("Account", "postcondition", "New Savings Account starts PendingVerification and Teller verification changes it to Active."),
        ("Transaction", "postcondition", "Transfer updates balances atomically; deposit creates Completed record and updates balance immediately."),
        ("Account", "authorization", "Only Admin freezes; Frozen blocks all outgoing transfers and withdrawals."),
        ("AuditLog", "invariant", "Freeze records AdministratorID and timestamp."),
    ])


def repair_115(sample: dict[str, Any]) -> None:
    sample["usecase"] = U("Retail Banking System", [("Customer", PRIMARY), ("Bank Teller", PRIMARY), ("System Administrator", PRIMARY), ("Fraud Detection Engine", SECONDARY)], [
        ("Authenticate Secure Session", "Customer authenticates before a transaction."), ("Transfer Funds", "Customer transfers within balance and RiskProfile daily limit."),
        ("Open Account", "Teller opens a residency-compatible Account for a complete profile."), ("Close Account", "Teller closes an eligible Account."),
        ("Update Customer Information", "Teller updates Customer Profile."), ("Process Cash Deposit", "Teller records a cash deposit."),
        ("Process Cash Withdrawal", "Teller checks daily limit and physical funds."), ("Manage Users", "Administrator manages system users."),
        ("Define Interest Rate Schedule", "Administrator updates applicable interest schedule."), ("Recalculate Accrued Interest", "System recalculates Savings projections."),
        ("Audit Transaction Logs", "Administrator audits immutable logs."), ("Freeze Suspicious Accounts", "Fraud engine freezes Accounts on suspicious activity."),
    ], [("Customer", "Authenticate Secure Session"), ("Customer", "Transfer Funds"), ("Bank Teller", "Open Account"), ("Bank Teller", "Close Account"), ("Bank Teller", "Update Customer Information"), ("Bank Teller", "Process Cash Deposit"), ("Bank Teller", "Process Cash Withdrawal"), ("System Administrator", "Manage Users"), ("System Administrator", "Define Interest Rate Schedule"), ("System Administrator", "Recalculate Accrued Interest"), ("System Administrator", "Audit Transaction Logs"), ("Fraud Detection Engine", "Freeze Suspicious Accounts")], [
        ("Authenticate Secure Session", "precondition", "A valid secure session is required before Customer transactions."),
        ("Transfer Funds", "precondition", "Amount is positive, source balance is sufficient, and amount is within RiskProfile daily limit."),
        ("Transfer Funds", "postcondition", "Account Active changes to Pending during transfer and returns Active only after atomic debit and credit."),
        ("Transfer Funds", "postcondition", "Insufficient funds rejects transaction, logs Failure Event, and notifies Customer."),
        ("Open Account", "precondition", "Customer Profile is complete and Account Type matches residency."),
        ("Process Cash Withdrawal", "precondition", "Daily withdrawal limit and physical cash availability both permit withdrawal."),
        ("Define Interest Rate Schedule", "postcondition", "Update recalculates projected Accrued Interest for all applicable Savings Accounts."),
        ("Audit Transaction Logs", "authorization", "Locked Transaction Log cannot be modified; attempt is denied and creates Security Alert."),
        ("Freeze Suspicious Accounts", "postcondition", "Suspicious activity changes every affected Account to Frozen."),
    ])
    edit_class(sample["class"], rules=[
        ("CustomerProfile", "uniqueness", "Verified Tax Identification Number is unique and profile must be complete before account opening."),
        ("FundsTransfer", "precondition", "SecureSession is valid, amount is positive, balance is sufficient, and RiskProfile limit is not exceeded."),
        ("FundsTransfer", "postcondition", "Debit and credit are atomic; failure creates TransactionRejection and FailureEvent and notifies Customer."),
        ("InterestRateSchedule", "postcondition", "Update recalculates projected accrued interest for applicable SavingsAccounts."),
        ("TransactionLog", "authorization", "Locked log modification is denied and creates SecurityAlert."),
        ("Account", "postcondition", "FraudDetectionEngine changes suspicious Accounts to Frozen."),
    ])


def repair_116(sample: dict[str, Any]) -> None:
    add_uc_rules(sample["usecase"], [
        ("Open Savings Account", "uniqueness", "Tax Identification Number and Account Number are unique; Account belongs to exactly one Customer."),
        ("Process Wire Transfer", "authorization", "Amount above 10000 requires Branch Manager secondary authorization."),
        ("Authorize Transaction", "authorization", "Branch Manager may authorize high-value transactions and override flagged-account blocks."),
        ("Freeze Account", "postcondition", "Suspicious activity changes Account to Frozen; Frozen withdrawal returns Transaction Denied."),
        ("Generate Performance Report", "authorization", "Only Branch Manager generates monthly branch performance reports."),
    ])
    edit_class(sample["class"], rules=[
        ("Account", "uniqueness", "Account Number is unique, Account belongs to exactly one Customer, and AccountType is required."),
        ("Account", "postcondition", "Suspicious activity sets Frozen and a Frozen withdrawal returns Transaction Denied."),
        ("BranchReport", "authorization", "Only BranchManager generates monthly branch performance report."),
    ])


def build_117(requirements: str) -> dict[str, Any]:
    usecase = U("Retail Banking System", [("Customer", PRIMARY), ("Bank Teller", PRIMARY), ("Bank Manager", PRIMARY), ("System Administrator", PRIMARY), ("Automated Clearing House", SECONDARY)], [
        ("Submit Savings Account Application", "Customer submits identity and initial deposit."), ("Validate Customer Identity", "Teller checks duplicate Tax Identification Number."),
        ("Verify Minimum Initial Deposit", "Teller confirms at least 50.00 is deposited."), ("Open Savings Account", "Teller creates PendingVerification Savings Account."),
        ("Transfer Funds", "Customer transfers between Active Checking and Savings Accounts."), ("Record Ledger Transaction", "ACH records a uniquely identified atomic transfer."),
        ("Request High Value Withdrawal", "Customer requests a cash withdrawal."), ("Authorize High Value Withdrawal", "Manager signs or rejects withdrawal above 5000.00."),
        ("Freeze Suspicious Account", "Administrator changes an Account to Frozen."), ("Block Frozen Account Activity", "System blocks outgoing transfer and ATM withdrawal."),
        ("Audit Account Freeze", "Administrator identity and timestamp are recorded."),
    ], [("Customer", "Submit Savings Account Application"), ("Bank Teller", "Validate Customer Identity"), ("Bank Teller", "Verify Minimum Initial Deposit"), ("Bank Teller", "Open Savings Account"), ("Customer", "Transfer Funds"), ("Automated Clearing House", "Record Ledger Transaction"), ("Customer", "Request High Value Withdrawal"), ("Bank Manager", "Authorize High Value Withdrawal"), ("System Administrator", "Freeze Suspicious Account"), ("System Administrator", "Block Frozen Account Activity"), ("System Administrator", "Audit Account Freeze")], [
        ("Validate Customer Identity", "uniqueness", "Tax Identification Number is unique; duplicate identity rejects the application with Duplicate Identity."),
        ("Verify Minimum Initial Deposit", "precondition", "Initial deposit is at least 50.00."), ("Open Savings Account", "postcondition", "New Account status is PendingVerification."),
        ("Transfer Funds", "precondition", "Source is Active and amount is positive and no greater than available balance."),
        ("Record Ledger Transaction", "postcondition", "Source debit and destination credit are atomic and a unique Transaction ID is recorded."),
        ("Authorize High Value Withdrawal", "precondition", "Withdrawal above 5000.00 requires Manager digital signature."),
        ("Authorize High Value Withdrawal", "postcondition", "Signature changes Requested to Authorized; denial changes to Rejected and preserves funds."),
        ("Freeze Suspicious Account", "authorization", "Only System Administrator freezes the Account."),
        ("Block Frozen Account Activity", "postcondition", "Frozen blocks every outgoing transfer and ATM withdrawal."),
        ("Audit Account Freeze", "invariant", "Audit Log records Administrator ID and timestamp."),
    ])
    classes = [
        c("Customer", [a("customerId", "String"), a("taxIdentificationNumber", "String")], [m("applyForSavings", "AccountApplication"), m("transfer", "Transaction", ("source", "Account"), ("destination", "Account"), ("amount", "decimal"))]),
        c("Account", [a("accountNumber", "String"), a("balance", "decimal"), a("status", "AccountStatus")], [m("freeze", "void")], True),
        c("SavingsAccount", [a("minimumInitialBalance", "decimal")], []), c("CheckingAccount", [a("atmEnabled", "boolean")], []),
        c("AccountApplication", [a("applicationId", "String"), a("initialDeposit", "decimal")], [m("validate", "boolean")]),
        c("Transaction", [a("transactionId", "String"), a("amount", "decimal"), a("status", "TransactionStatus"), a("type", "TransactionType")], [m("authorize", "void"), m("reject", "void"), m("complete", "void")]),
        c("TransactionLedger", [a("ledgerId", "String")], [m("record", "void", ("transaction", "Transaction"))]),
        c("WithdrawalAuthorization", [a("authorizationId", "String"), a("requestedAmount", "decimal")], [m("approve", "void", ("signature", "DigitalSignature")), m("deny", "void")]),
        c("DigitalSignature", [a("signatureId", "String"), a("signedAt", "DateTime")], []),
        c("AuditLog", [a("auditId", "String"), a("administratorId", "String"), a("createdAt", "DateTime")], [m("recordFreeze", "void")]),
        c("BankTeller", [a("tellerId", "String")], [m("openSavingsAccount", "SavingsAccount", ("application", "AccountApplication"))]),
        c("BankManager", [a("managerId", "String")], [m("authorizeWithdrawal", "void", ("authorization", "WithdrawalAuthorization"))]),
        c("SystemAdministrator", [a("administratorId", "String")], [m("freezeAccount", "void", ("account", "Account"))]),
        c("ACHSettlement", [a("settlementId", "String"), a("settledAt", "DateTime")], [m("settle", "void", ("transaction", "Transaction"))]),
        c("ATMWithdrawal", [a("withdrawalId", "String"), a("amount", "decimal")], []),
        e("AccountStatus", ["PENDING_VERIFICATION", "ACTIVE", "FROZEN"]), e("TransactionStatus", ["REQUESTED", "AUTHORIZED", "REJECTED", "COMPLETED"]), e("TransactionType", ["INTERNAL_TRANSFER", "CASH_WITHDRAWAL", "ATM_WITHDRAWAL"]),
    ]
    relations = [
        r("SavingsAccount", "Account", "inheritance"), r("CheckingAccount", "Account", "inheritance"), r("Customer", "Account", "association", "accounts", "1", "1..*"),
        r("Customer", "AccountApplication", "composition", "applications", "1", "0..*"), r("TransactionLedger", "Transaction", "composition", "transactions", "1", "0..*"),
        r("Transaction", "Account", "association", "sourceAccount", "0..*", "1"), r("Transaction", "Account", "association", "destinationAccount", "0..*", "1"),
        r("Transaction", "WithdrawalAuthorization", "composition", "withdrawalAuthorization", "1", "0..1"), r("WithdrawalAuthorization", "DigitalSignature", "composition", "managerSignature", "1", "0..1"),
        r("SystemAdministrator", "AuditLog", "association", "auditEvents", "1", "0..*"), r("Transaction", "ACHSettlement", "composition", "settlement", "1", "0..1"),
        r("CheckingAccount", "ATMWithdrawal", "composition", "atmWithdrawals", "1", "0..*"), r("Account", "AccountStatus", "dependency"), r("Transaction", "TransactionStatus", "dependency"), r("Transaction", "TransactionType", "dependency"),
    ]
    class_diagram = C(classes, relations, [
        ("Customer", "uniqueness", "Tax Identification Number is unique; duplicate identity rejects AccountApplication."),
        ("AccountApplication", "precondition", "Initial deposit is at least 50.00."), ("SavingsAccount", "postcondition", "New Savings Account starts PendingVerification."),
        ("Transaction", "precondition", "Source Account is Active and amount is positive and no greater than available balance."),
        ("Transaction", "postcondition", "Debit and credit are atomic and unique TransactionID is recorded in TransactionLedger."),
        ("WithdrawalAuthorization", "precondition", "Amount above 5000.00 requires BankManager DigitalSignature."),
        ("WithdrawalAuthorization", "postcondition", "Signature changes Requested to Authorized; denial changes to Rejected without moving funds."),
        ("Account", "authorization", "Only SystemAdministrator freezes an Account."),
        ("Account", "invariant", "Frozen Account blocks all outgoing transfers and ATM withdrawals."),
        ("AuditLog", "invariant", "Freeze records Administrator ID and timestamp."),
    ])
    return {"schemaVersion": "1.2", "id": "sample_117", "domain": "retail banking", "size": "large", "language": "en", "style": "user stories", "requirements": requirements, "usecase": usecase, "class": class_diagram}


REPAIRS = {
    100: repair_100, 101: repair_101, 102: repair_102, 103: repair_103, 104: repair_104, 105: repair_105,
    106: repair_106, 107: repair_107, 108: repair_108, 109: repair_109, 110: repair_110, 111: repair_111,
    112: repair_112, 113: repair_113, 114: repair_114, 115: repair_115, 116: repair_116,
}

SOURCE_RUN = {
    100: "pilot-3.5-controlled-v7", 101: "pilot-3.1-controlled-v4", 102: "pilot-3.1-controlled-v4",
    103: "pilot-3.5-controlled-v7", 104: "pilot-3.5-controlled-v7", 105: "pilot-3.5-controlled-v7",
    106: "pilot-3.5-controlled-v7", 107: "pilot-3.5-controlled-v7", 108: "pilot-3.5-controlled-v7",
    109: "pilot-3.1-controlled-v4", 110: "pilot-3.5-controlled-v7", 111: "pilot-3.1-controlled-v4",
    112: "pilot-3.1-controlled-v4", 113: "pilot-3.5-controlled-v7", 114: "pilot-3.1-controlled-v4",
    115: "pilot-3.5-controlled-v7", 116: "pilot-3.1-controlled-v4",
}

def load_sources() -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
    samples: dict[str, dict[str, Any]] = {}
    source_models: dict[str, str] = {}
    raw_root = ROOT / "ml/data-pipeline/datasets/raw"
    for run_name in set(SOURCE_RUN.values()):
        for line in (raw_root / run_name / "samples.jsonl").read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            sample_id = row["sample"]["id"]
            number = int(sample_id.removeprefix("sample_"))
            if SOURCE_RUN.get(number) == run_name:
                samples[sample_id] = row["sample"]
                source_models[sample_id] = row["provenance"]["class"]["generator"]
    return samples, source_models


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true", help="replace only this generator's reviewed artifacts")
    args = parser.parse_args()
    accepted_dir = HERE / "accepted"
    attempts_dir = HERE / "attempts"
    ledger_path = HERE / "ledger.jsonl"
    manifest_path = HERE / "manifest.json"
    planned = [accepted_dir / f"sample_{number}.json" for number in range(100, 118)] + [
        attempts_dir / f"sample_{number}.{kind}.reviewed.json" for number in range(100, 118) for kind in ("usecase", "class")
    ] + [ledger_path, manifest_path]
    if any(path.exists() for path in planned) and not args.force:
        raise SystemExit("refusing to overwrite reviewed evidence")

    taxonomy = load_taxonomy(ROOT / "ml/data-pipeline/config/taxonomy.yaml")
    seed_rows = list(seeds(taxonomy, 18))
    stages = [json.loads(line) for line in (ROOT / "ml/data-pipeline/datasets/raw/pilot-3.5-controlled-v4/stages.jsonl").read_text(encoding="utf-8").splitlines() if line]
    requirements = {row["jobId"]: row["requirements"] for row in stages if row.get("stage") == "requirements"}
    sources, source_models = load_sources()
    jar_path = Path(os.environ.get("TEMP", "")) / "plantuml-1.2026.8.jar"
    jar = jar_path if jar_path.is_file() else None

    reviewed: dict[str, dict[str, Any]] = {}
    provenance: list[dict[str, Any]] = []
    for seed in seed_rows:
        number = 100 + seed.index
        sample_id = seed.sample_id
        requirement = requirements[seed.job_id_for(V0_PROMPT_VERSION)]
        if number == 117:
            sample = build_117(requirement)
            source_sample = None
            source_run = "terminal-reject-in-both-paired-pilots"
            source_model = None
        else:
            source_sample = sources[sample_id]
            sample = copy.deepcopy(source_sample)
            REPAIRS[number](sample)
            source_run = SOURCE_RUN[number]
            source_model = source_models[sample_id]

        assert sample["requirements"] == requirement
        assert sample["domain"] == seed.domain.name and sample["size"] == seed.size.id and sample["style"] == (seed.style.sampleValue or seed.style.id)
        for kind in ("usecase", "class"):
            parsed = parse_diagram(json.dumps(sample[kind], ensure_ascii=False, separators=(",", ":")), kind, plantuml_jar=jar, normalize_ids=False)
            assert parsed.value == sample[kind]
        sample = validate_sample(sample)
        assert seed.size.minUseCases <= len(sample["usecase"]["useCases"]) <= seed.size.maxUseCases
        assert seed.size.minClasses <= len(sample["class"]["classes"]) <= seed.size.maxClasses
        assert sum(len(item["methods"]) for item in sample["class"]["classes"]) > 0
        reviewed[sample_id] = sample
        requirements_sha = hashlib.sha256(requirement.encode("utf-8")).hexdigest()
        for kind in ("usecase", "class"):
            provenance.append({
                "sampleId": sample_id,
                "jobId": seed.job_id_for(V0_PROMPT_VERSION),
                "diagram": kind,
                "status": "accepted-reviewed",
                "reviewer": "codex-semantic-review",
                "sourceRun": source_run,
                "sourceModel": source_model,
                "sourceSampleSha256": compact_sha(source_sample) if source_sample is not None else None,
                "requirementsSha256": requirements_sha,
                "outputSha256": compact_sha(sample[kind]),
                "plantumlRan": jar is not None,
            })

    accepted_dir.mkdir(parents=True, exist_ok=True)
    attempts_dir.mkdir(parents=True, exist_ok=True)
    for sample_id, sample in reviewed.items():
        (accepted_dir / f"{sample_id}.json").write_text(json.dumps(sample, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        for kind in ("usecase", "class"):
            (attempts_dir / f"{sample_id}.{kind}.reviewed.json").write_text(json.dumps(sample[kind], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    ledger_path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in provenance), encoding="utf-8")

    entries: list[dict[str, Any]] = []
    for number in range(100, 150):
        relative = f"accepted/sample_{number}.json"
        path = (HERE / relative).resolve()
        sample = json.loads(path.read_text(encoding="utf-8"))
        validate_sample(sample)
        if number <= 117:
            producer = "codex-semantic-review"
        elif number <= 125 or number >= 134:
            producer = "codex-semantic-repair"
        else:
            producer = "codex-manual-teacher"
        entries.append({
            "sampleId": f"sample_{number}",
            "path": relative,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "producer": producer,
        })
    manifest = {
        "reviewedDatasetVersion": "candidate-v1",
        "schemaVersion": "1.2",
        "firstSample": "sample_100",
        "lastSample": "sample_149",
        "count": 50,
        "status": "candidate-pending-judge-dedup-human-review",
        "samples": entries,
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"reviewed=18 totalManifest={len(entries)} diagramsRendered={36 if jar else 0} PASS")


if __name__ == "__main__":
    main()

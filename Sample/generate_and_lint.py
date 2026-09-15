#!/usr/bin/env python3
"""UML samples — schema v1.1. Source of truth = the sample definitions in this file.

Usage:
  python3 generate_and_lint.py            # lint; write JSON + JSONL only if the whole batch is clean
  python3 generate_and_lint.py --check    # lint + compare against canonical files; never writes
  python3 generate_and_lint.py --output-dir DIR
Exit code is non-zero on any lint error or drift. All I/O is UTF-8.
"""
import json, re, os, sys, argparse, math

SCHEMA_VERSION = "1.1"
HERE = os.path.dirname(os.path.abspath(__file__))

# ---------------- helpers ----------------
def A(name, type_, vis="private", static=False, nullable=False, derived=False, default=None):
    d = {"name": name, "type": type_, "visibility": vis}
    if static: d["isStatic"] = True
    if nullable: d["isNullable"] = True
    if derived: d["isDerived"] = True
    if default is not None: d["defaultValue"] = default
    return d
def M(name, ret="void", vis="public", params=None, static=False):
    d = {"name": name, "returnType": ret, "visibility": vis,
         "params": [{"name": n, "type": t} for n, t in (params or [])]}
    if static: d["isStatic"] = True
    return d
def C(id_, name, attrs=(), methods=(), abstract=False):
    return {"id": id_, "name": name, "kind": "class", "isAbstract": abstract,
            "attributes": list(attrs), "methods": list(methods)}
def I(id_, name, methods=()):
    return {"id": id_, "name": name, "kind": "interface", "isAbstract": True,
            "attributes": [], "methods": list(methods)}
def E(id_, name, literals):
    return {"id": id_, "name": name, "kind": "enum", "isAbstract": False,
            "attributes": [], "methods": [], "literals": list(literals)}
def R(type_, f, t, fm=None, tm=None, label=None):
    d = {"type": type_, "from": f, "to": t}
    if fm is not None: d["fromMultiplicity"] = fm
    if tm is not None: d["toMultiplicity"] = tm
    if label: d["label"] = label
    return d
def act(id_, name, kind="primary"): return {"id": id_, "name": name, "kind": kind}
def uc(id_, name, desc): return {"id": id_, "name": name, "description": desc}
def ur(type_, f, t, cond=None):
    d = {"type": type_, "from": f, "to": t}
    if cond: d["condition"] = cond
    return d
def K(target, category, text): return {"target": target, "category": category, "text": text}

def UCD(system, actors, usecases, relations, constraints=()):
    rels = [{"id": f"r{i}", **r} for i, r in enumerate(relations, 1)]
    cons = [{"id": f"k{i}", **k} for i, k in enumerate(constraints, 1)]
    return {"schemaVersion": SCHEMA_VERSION, "system": {"name": system},
            "actors": actors, "useCases": usecases, "relations": rels, "constraints": cons}
def CD(classes, relations, constraints=()):
    rels = [{"id": f"e{i}", **r} for i, r in enumerate(relations, 1)]
    cons = [{"id": f"k{i}", **k} for i, k in enumerate(constraints, 1)]
    return {"schemaVersion": SCHEMA_VERSION, "classes": classes, "relations": rels, "constraints": cons}
def S(id_, domain, size, style, req, ucd, cd):
    return {"schemaVersion": SCHEMA_VERSION, "id": id_, "domain": domain, "size": size,
            "language": "en", "style": style, "requirements": req, "usecase": ucd, "class": cd}

PRE, POST, INV, DER, UNI, AUTH = "precondition", "postcondition", "invariant", "derivation", "uniqueness", "authorization"
samples = []

# ============ 001 Library ============
samples.append(S("sample_001", "library management", "small", "prose",
"The city library needs a system to manage book lending. Members can search the catalog by title, author or ISBN, and borrow physical copies of books. Before a loan is created the system verifies that the chosen copy is available. A member may borrow a copy for 14 days and return it at the front desk. Each book title can have several physical copies, and every copy has its own barcode; a librarian may register a title before any copy exists. When a copy is returned after its due date, the member must pay a late fee before the return is completed; the fee is a fixed daily rate multiplied by the number of overdue days. Librarians maintain the catalog: they add new titles, register new copies and remove damaged copies. Librarians also process returns on behalf of members. The system tracks every loan with its borrow date, due date, return date and status (active, returned or overdue); a loan becomes overdue as soon as the due date has passed without a return.",
UCD("Library Management System",
 [act("a1","Member"), act("a2","Librarian")],
 [uc("uc1","Search Catalog","Find books by title, author or ISBN."),
  uc("uc2","Borrow Book","Check out a copy for 14 days."),
  uc("uc3","Check Copy Availability","Verify that a copy is not currently on loan."),
  uc("uc4","Return Book","Record the return of a borrowed copy."),
  uc("uc5","Pay Late Fee","Pay the fine for an overdue copy."),
  uc("uc6","Manage Catalog","Add titles, register copies and remove damaged copies.")],
 [ur("association","a1","uc1"), ur("association","a1","uc2"), ur("association","a1","uc4"),
  ur("association","a2","uc4"), ur("association","a2","uc6"),
  ur("include","uc2","uc3"),
  ur("extend","uc5","uc4","copy is returned after its due date")],
 [K("uc4",PRE,"If the copy is overdue, the late fee must be paid before the return is completed."),
  K("uc2",POST,"A loan is created with dueDate = borrowDate + 14 days.")]),
CD([
  C("c1","Member",[A("id","UUID"),A("name","String"),A("email","String"),A("joinedAt","Date")]),
  C("c2","Book",[A("isbn","String"),A("title","String"),A("author","String"),A("publishedYear","int")],
      [M("addCopy","BookCopy",params=[("barcode","String")]),M("removeCopy",params=[("copy","BookCopy")]),M("availableCopies","int")]),
  C("c3","BookCopy",[A("barcode","String")],[M("isAvailable","boolean")]),
  C("c4","Loan",[A("id","UUID"),A("borrowDate","Date"),A("dueDate","Date"),A("returnDate","Date",nullable=True),A("status","LoanStatus")],
      [M("isOverdue","boolean"),M("overdueDays","int"),M("close")]),
  C("c5","Fine",[A("DAILY_RATE","decimal","public",static=True,default="0.50"),A("amount","decimal"),A("isPaid","boolean"),A("paidAt","DateTime",nullable=True)],[M("pay")]),
  E("c6","LoanStatus",["ACTIVE","RETURNED","OVERDUE"])],
 [R("composition","c2","c3","1","0..*","copies"),
  R("association","c1","c4","1","0..*","borrows"),
  R("association","c4","c3","0..*","1","copy"),
  R("composition","c4","c5","1","0..1","fine"),
  R("dependency","c4","c6")],
 [K("c4",DER,"isOverdue() = returnDate is null and today > dueDate; status is OVERDUE whenever isOverdue() is true."),
  K("c4",PRE,"close() succeeds only if not isOverdue() or the associated Fine has isPaid = true."),
  K("c4",POST,"close() sets returnDate = today and status = RETURNED."),
  K("c4",INV,"returnDate is null exactly while status is ACTIVE or OVERDUE."),
  K("c3",DER,"isAvailable() = no Loan of this copy has returnDate null."),
  K("c3",UNI,"A BookCopy has at most one Loan whose returnDate is null."),
  K("c5",DER,"amount = DAILY_RATE * overdueDays of the owning Loan.")])))

# ============ 002 Cinema ============
samples.append(S("sample_002", "cinema ticket booking", "medium", "bullet list",
"Requirements for an online cinema ticket booking platform:\n- A cinema chain has several cinemas; each cinema has multiple auditoriums and each auditorium has a fixed layout of seats.\n- Admins manage movies (title, duration, rating, poster) and showtimes (movie, auditorium, start time, base price).\n- Any customer can browse showtimes by movie, cinema and date.\n- To book tickets, a customer selects one or more seats for a showtime and pays online through an external payment gateway. A booking always contains at least one ticket, and a seat cannot be sold twice for the same showtime.\n- During payment the customer may enter a discount code; if it is valid the discount is applied to the total.\n- Registered members can view their booking history and cancel a booking up to two hours before the showtime; if the booking had been paid, the payment is refunded through the payment gateway.\n- Bookings have a status: pending, confirmed, cancelled. Every payment attempt is recorded with a status: initiated, succeeded, failed, refunded; a booking is charged at most once.",
UCD("Cinema Ticket Booking System",
 [act("a1","Customer"), act("a2","Registered Member"), act("a3","Admin"), act("a4","Payment Gateway","secondary")],
 [uc("uc1","Browse Showtimes","View showtimes filtered by movie, cinema and date."),
  uc("uc2","Select Seats","Pick available seats for a showtime."),
  uc("uc3","Book Tickets","Create a booking containing one or more tickets."),
  uc("uc4","Make Payment","Pay the booking total via the payment gateway."),
  uc("uc5","Apply Discount Code","Apply a valid discount code to the total."),
  uc("uc6","Cancel Booking","Cancel a booking at least two hours before the showtime."),
  uc("uc7","Refund Payment","Return the paid amount through the payment gateway."),
  uc("uc8","View Booking History","List past and upcoming bookings."),
  uc("uc9","Manage Movies","Create, update and remove movies."),
  uc("uc10","Manage Showtimes","Schedule showtimes in auditoriums.")],
 [ur("generalization","a2","a1"),
  ur("association","a1","uc1"), ur("association","a1","uc3"),
  ur("association","a2","uc6"), ur("association","a2","uc8"),
  ur("association","a3","uc9"), ur("association","a3","uc10"),
  ur("association","a4","uc4"), ur("association","a4","uc7"),
  ur("include","uc3","uc2"), ur("include","uc3","uc4"),
  ur("extend","uc5","uc4","customer enters a valid discount code"),
  ur("extend","uc7","uc6","booking has a succeeded payment")],
 [K("uc6",PRE,"Allowed only if the booking status is PENDING or CONFIRMED and now <= showtime start time - 2 hours."),
  K("uc2",PRE,"Only seats without a ticket in a CONFIRMED or PENDING booking for the showtime can be selected.")]),
CD([
  C("c1","CinemaChain",[A("id","UUID"),A("name","String")]),
  C("c2","Cinema",[A("id","UUID"),A("name","String"),A("address","String")]),
  C("c3","Auditorium",[A("id","UUID"),A("name","String"),A("capacity","int")]),
  C("c4","Seat",[A("id","UUID"),A("row","String"),A("number","int")]),
  C("c5","Movie",[A("id","UUID"),A("title","String"),A("durationMinutes","int"),A("rating","String"),A("posterUrl","String")]),
  C("c6","Showtime",[A("id","UUID"),A("startTime","DateTime"),A("basePrice","decimal")],[M("availableSeats","List<Seat>")]),
  C("c7","Customer",[A("id","UUID"),A("email","String"),A("isRegistered","boolean")]),
  C("c8","Booking",[A("id","UUID"),A("createdAt","DateTime"),A("totalAmount","decimal",derived=True),A("status","BookingStatus")],
      [M("calculateTotal","decimal"),M("confirm"),M("cancel")]),
  C("c9","Ticket",[A("id","UUID"),A("price","decimal"),A("qrCode","String")]),
  C("c10","Payment",[A("id","UUID"),A("amount","decimal"),A("status","PaymentStatus"),A("gatewayRef","String",nullable=True),A("createdAt","DateTime")],[M("refund")]),
  C("c11","DiscountCode",[A("code","String"),A("percentage","int"),A("validUntil","Date")],[M("isValid","boolean")]),
  E("c12","BookingStatus",["PENDING","CONFIRMED","CANCELLED"]),
  E("c13","PaymentStatus",["INITIATED","SUCCEEDED","FAILED","REFUNDED"])],
 [R("aggregation","c1","c2","1","1..*","cinemas"),
  R("composition","c2","c3","1","1..*","auditoriums"),
  R("composition","c3","c4","1","1..*","seats"),
  R("association","c6","c5","0..*","1","movie"),
  R("association","c6","c3","0..*","1","auditorium"),
  R("association","c8","c7","0..*","1","customer"),
  R("composition","c8","c9","1","1..*","tickets"),
  R("association","c9","c4","0..*","1","seat"),
  R("association","c9","c6","0..*","1","showtime"),
  R("association","c8","c10","1","0..*","payments"),
  R("association","c8","c11","0..*","0..1","discount"),
  R("dependency","c8","c12"), R("dependency","c10","c13")],
 [K("c9",UNI,"No two Tickets whose Booking status is PENDING or CONFIRMED share the same (showtime, seat)."),
  K("c8",UNI,"A Booking has at most one Payment with status SUCCEEDED."),
  K("c8",INV,"status is CONFIRMED if and only if one Payment has status SUCCEEDED and the booking is not cancelled."),
  K("c8",DER,"totalAmount = sum of ticket prices minus the discount percentage; stored as a snapshot at confirmation."),
  K("c8",PRE,"cancel() is allowed only if status is PENDING or CONFIRMED and now <= showtime.startTime - 2 hours."),
  K("c8",POST,"cancel() sets status = CANCELLED and, if a SUCCEEDED Payment exists, calls refund() on it (status becomes REFUNDED)."),
  K("c8",INV,"All Tickets of a Booking belong to the same Showtime.")])))

# ============ 003 Food delivery ============
samples.append(S("sample_003", "online food delivery", "medium", "user stories",
"As a customer, I want to browse restaurants and their menus so that I can choose what to eat.\nAs a customer, I want to place an order with several menu items from a single restaurant, enter the delivery address for that order and pay online so that my food is prepared and delivered where I want.\nAs a customer, I want to apply a promotion code while placing an order so that I get a discount.\nAs a customer, I want to cancel my order as long as the restaurant has not accepted it yet.\nAs a customer, I want to track the status of my order (placed, accepted, rejected, preparing, delivering, delivered, cancelled) so that I know when it arrives.\nAs a customer, I want to rate a delivered order from one to five stars with an optional comment so that I can share feedback.\nAs a restaurant owner, I want to manage my restaurant's menu (add, edit, disable items) so that customers see current offerings.\nAs a restaurant owner, I want to accept or reject incoming orders, and mark an accepted order as preparing when the kitchen starts, so that I control my kitchen load.\nAs a delivery driver, I want to update the delivery status of an order assigned to me (picked up, delivered) so that the customer is informed.\nPayments are processed by an external payment gateway. Customers, restaurant owners and drivers are all users of the platform with a shared account model.",
UCD("Food Delivery Platform",
 [act("a1","Customer"), act("a2","Restaurant Owner"), act("a3","Delivery Driver"), act("a4","Payment Gateway","secondary")],
 [uc("uc1","Browse Restaurants","View restaurants and their menus."),
  uc("uc2","Place Order","Create an order with items from one restaurant and a delivery address."),
  uc("uc3","Pay for Order","Pay the order total online."),
  uc("uc4","Apply Promotion","Apply a promotion code to the order."),
  uc("uc5","Cancel Order","Cancel an order that has not been accepted."),
  uc("uc6","Track Order","Follow the order status in real time."),
  uc("uc7","Rate Order","Leave a 1-5 star rating after delivery."),
  uc("uc8","Manage Menu","Add, edit or disable menu items."),
  uc("uc9","Accept or Reject Order","Decide on an incoming order."),
  uc("uc10","Mark Order Preparing","Signal that the kitchen has started the order."),
  uc("uc11","Update Delivery Status","Report pickup and delivery.")],
 [ur("association","a1","uc1"), ur("association","a1","uc2"), ur("association","a1","uc5"), ur("association","a1","uc6"), ur("association","a1","uc7"),
  ur("association","a2","uc8"), ur("association","a2","uc9"), ur("association","a2","uc10"),
  ur("association","a3","uc11"), ur("association","a4","uc3"),
  ur("include","uc2","uc3"),
  ur("extend","uc4","uc2","customer has a promotion code")],
 [K("uc7",PRE,"Allowed only when the order status is DELIVERED."),
  K("uc5",PRE,"Allowed only while the order status is PLACED."),
  K("uc2",INV,"All items in an order belong to the same restaurant.")]),
CD([
  C("c1","User",[A("id","UUID","protected"),A("name","String","protected"),A("email","String","protected"),A("phone","String","protected"),A("passwordHash","String","protected")],[],abstract=True),
  C("c2","Customer",[A("defaultAddress","String",nullable=True)]),
  C("c3","RestaurantOwner",[A("businessLicense","String")]),
  C("c4","Driver",[A("vehiclePlate","String"),A("isAvailable","boolean")]),
  C("c5","Restaurant",[A("id","UUID"),A("name","String"),A("address","String"),A("isOpen","boolean")],[M("addMenuItem","MenuItem",params=[("name","String"),("price","decimal")])]),
  C("c6","MenuItem",[A("id","UUID"),A("name","String"),A("price","decimal"),A("isAvailable","boolean")],[M("update",params=[("name","String"),("price","decimal")]),M("disable")]),
  C("c7","Order",[A("id","UUID"),A("createdAt","DateTime"),A("deliveryAddress","String"),A("status","OrderStatus"),A("totalAmount","decimal",derived=True)],
      [M("calculateTotal","decimal"),M("applyPromotion",params=[("promotion","Promotion")]),M("accept"),M("reject"),M("startPreparing"),M("cancel"),M("rate",params=[("stars","int"),("comment","String")])]),
  C("c8","OrderItem",[A("quantity","int"),A("unitPrice","decimal")],[M("subtotal","decimal")]),
  C("c9","Payment",[A("id","UUID"),A("amount","decimal"),A("isSuccessful","boolean"),A("gatewayRef","String",nullable=True)]),
  C("c10","Delivery",[A("id","UUID"),A("pickedUpAt","DateTime",nullable=True),A("deliveredAt","DateTime",nullable=True)],[M("markPickedUp"),M("markDelivered")]),
  C("c11","Promotion",[A("code","String"),A("discountPercent","int"),A("expiresAt","Date")],[M("isValid","boolean")]),
  C("c12","Rating",[A("stars","int"),A("comment","String",nullable=True),A("createdAt","DateTime")]),
  E("c13","OrderStatus",["PLACED","ACCEPTED","REJECTED","PREPARING","DELIVERING","DELIVERED","CANCELLED"])],
 [R("inheritance","c2","c1"), R("inheritance","c3","c1"), R("inheritance","c4","c1"),
  R("association","c3","c5","1","1..*","owns"),
  R("composition","c5","c6","1","0..*","menu"),
  R("association","c2","c7","1","0..*","places"),
  R("association","c7","c5","0..*","1","restaurant"),
  R("composition","c7","c8","1","1..*","items"),
  R("association","c8","c6","0..*","1","item"),
  R("association","c7","c9","1","1","payment"),
  R("association","c7","c10","1","0..1","delivery"),
  R("association","c10","c4","0..*","1","driver"),
  R("association","c7","c11","0..*","0..1","promotion"),
  R("composition","c7","c12","1","0..1","rating"),
  R("dependency","c7","c13")],
 [K("c7",INV,"Every OrderItem.item belongs to Order.restaurant."),
  K("c7",DER,"totalAmount = sum of OrderItem.subtotal() minus promotion discount; stored as a snapshot when the order is placed."),
  K("c7",PRE,"accept()/reject() require status PLACED; startPreparing() requires ACCEPTED; cancel() requires PLACED; rate() requires DELIVERED."),
  K("c7",POST,"accept() -> ACCEPTED; reject() -> REJECTED; startPreparing() -> PREPARING; cancel() -> CANCELLED; applyPromotion() requires promotion.isValid()."),
  K("c10",PRE,"markPickedUp() requires order status PREPARING; markDelivered() requires DELIVERING."),
  K("c10",POST,"markPickedUp() sets pickedUpAt and order status DELIVERING; markDelivered() sets deliveredAt and order status DELIVERED."),
  K("c12",INV,"1 <= stars <= 5.")])))

# ============ 004 Parking lot ============
samples.append(S("sample_004", "parking lot", "medium", "prose",
"A shopping mall wants software for its parking lot. The lot has a fixed number of parking spots, each of a given type: compact, large or motorbike. Vehicles are cars or motorbikes; at the entry terminal the driver declares whether the car is compact, and the system finds a free spot of the matching type (compact cars may also use a large spot if no compact spot is free), assigns it and issues a parking ticket with the entry time and the vehicle's license plate. A spot holds only one vehicle at a time. Drivers can check how many spots are available on a display board before entering. Exiting works as follows: the driver presents the ticket at the exit terminal, the system records the exit time and calculates the fee; parking is free if the total duration is at most 15 minutes, otherwise the whole duration is charged at the hourly rate, rounded up to full hours. If the fee is greater than zero the driver pays at the exit terminal and the payment is recorded; the barrier opens only after the ticket is closed. A parking attendant can also view available spots and generates a daily revenue report at closing time, listing the number of tickets and the total collected for that day.",
UCD("Parking Lot System",
 [act("a1","Driver"), act("a2","Parking Attendant")],
 [uc("uc1","Enter Parking Lot","Get a spot assigned and receive a ticket."),
  uc("uc2","Exit Parking Lot","Present the ticket, settle the fee and leave."),
  uc("uc3","Pay Parking Fee","Pay the calculated fee at the exit terminal."),
  uc("uc4","View Available Spots","See the number of free spots."),
  uc("uc5","Generate Daily Report","Produce the daily revenue report.")],
 [ur("association","a1","uc1"), ur("association","a1","uc2"), ur("association","a1","uc4"),
  ur("association","a2","uc4"), ur("association","a2","uc5"),
  ur("extend","uc3","uc2","calculated fee is greater than zero")],
 [K("uc2",POST,"Exit process: record exit time -> calculate fee -> (pay if fee > 0) -> close ticket -> open barrier."),
  K("uc1",PRE,"A ticket is issued only if a free spot of the required type (or a large spot for a compact car) exists.")]),
CD([
  C("c1","ParkingLot",[A("name","String"),A("hourlyRate","decimal")],
      [M("findFreeSpot","ParkingSpot",params=[("type","SpotType")]),M("availableCount","int"),
       M("issueTicket","ParkingTicket",params=[("vehicle","Vehicle")]),M("generateDailyReport","DailyRevenueReport",params=[("date","Date")])]),
  C("c2","ParkingSpot",[A("number","String"),A("type","SpotType")],[M("isOccupied","boolean")]),
  C("c3","Vehicle",[A("licensePlate","String","protected")],[M("requiredSpotType","SpotType")],abstract=True),
  C("c4","Car",[A("isCompact","boolean")]),
  C("c5","Motorbike",[]),
  C("c6","ParkingTicket",[A("FREE_MINUTES","int","public",static=True,default="15"),A("id","UUID"),A("entryTime","DateTime"),A("exitTime","DateTime",nullable=True),A("fee","decimal",nullable=True),A("isClosed","boolean")],
      [M("beginExit"),M("calculateFee","decimal",params=[("hourlyRate","decimal")]),M("close")]),
  C("c7","ParkingPayment",[A("id","UUID"),A("amount","decimal"),A("paidAt","DateTime")]),
  C("c8","DailyRevenueReport",[A("date","Date"),A("ticketCount","int",derived=True),A("totalRevenue","decimal",derived=True)]),
  E("c9","SpotType",["COMPACT","LARGE","MOTORBIKE"])],
 [R("composition","c1","c2","1","1..*","spots"),
  R("composition","c1","c6","1","0..*","tickets"),
  R("composition","c1","c8","1","0..*","reports"),
  R("inheritance","c4","c3"), R("inheritance","c5","c3"),
  R("association","c6","c3","0..*","1","vehicle"),
  R("association","c6","c2","0..*","1","spot"),
  R("composition","c6","c7","1","0..1","payment"),
  R("association","c8","c6","0..1","0..*","includes"),
  R("dependency","c2","c9")],
 [K("c2",DER,"isOccupied() = a ParkingTicket references this spot and has isClosed = false."),
  K("c2",UNI,"A ParkingSpot has at most one ParkingTicket with isClosed = false."),
  K("c3",DER,"requiredSpotType(): Motorbike -> MOTORBIKE; Car with isCompact -> COMPACT; other Car -> LARGE."),
  K("c6",INV,"exitTime and fee are null until beginExit() is called; beginExit() sets exitTime = now and fee = calculateFee(lot.hourlyRate)."),
  K("c6",DER,"calculateFee(): durationMinutes = exitTime - entryTime; fee = 0 if durationMinutes <= FREE_MINUTES, otherwise ceil(durationMinutes / 60) * hourlyRate."),
  K("c6",PRE,"close() requires exitTime not null and (fee = 0 or a ParkingPayment with amount = fee exists)."),
  K("c6",POST,"close() sets isClosed = true; the barrier opens only after close()."),
  K("c8",DER,"ticketCount and totalRevenue are computed over tickets with isClosed = true whose exitTime falls on the report date; stored as a snapshot when generated.")])))

# ============ 005 Hotel ============
samples.append(S("sample_005", "hotel reservation", "medium", "prose",
"A boutique hotel needs a reservation and front-desk system. The hotel has rooms of different room types (single, double, suite), each type with a nightly rate that receptionists can update. Guests search available rooms for a date range and make a reservation; making a reservation always starts with a room search for the date range. A reservation is for one room and has a status of pending, confirmed, cancelled or completed: it is pending when created and a receptionist confirms it. Guests or receptionists can cancel a reservation as long as the guest has not checked in. On arrival the receptionist checks the guest in, which opens a stay and an invoice for that reservation; the invoice starts with the room charges. During the stay the guest can request room service, and each request is added as a line on the invoice. At check-out the receptionist closes the stay, which completes the reservation, and the guest pays the invoice through the payment gateway; if the guest belongs to the loyalty program a discount is applied to the bill. Housekeeping staff update the room status (available, occupied, cleaning, maintenance) after cleaning.",
UCD("Hotel Reservation System",
 [act("a1","Guest"), act("a2","Receptionist"), act("a3","Housekeeping Staff"), act("a4","Payment Gateway","secondary")],
 [uc("uc1","Search Rooms","Find available rooms for a date range."),
  uc("uc2","Make Reservation","Reserve a room for a date range."),
  uc("uc3","Confirm Reservation","Turn a pending reservation into a confirmed one."),
  uc("uc4","Cancel Reservation","Cancel a reservation before check-in."),
  uc("uc5","Check In","Open a stay and an invoice for a reservation."),
  uc("uc6","Check Out","Close the stay, complete the reservation and settle the invoice."),
  uc("uc7","Pay Bill","Pay the invoice total."),
  uc("uc8","Apply Loyalty Discount","Reduce the bill for loyalty members."),
  uc("uc9","Request Room Service","Order a service that is billed on the invoice."),
  uc("uc10","Update Room Status","Set the housekeeping status of a room."),
  uc("uc11","Manage Room Rates","Update nightly rates per room type.")],
 [ur("association","a1","uc1"), ur("association","a1","uc2"), ur("association","a1","uc4"), ur("association","a1","uc7"), ur("association","a1","uc9"),
  ur("association","a2","uc2"), ur("association","a2","uc3"), ur("association","a2","uc4"), ur("association","a2","uc5"), ur("association","a2","uc6"), ur("association","a2","uc11"),
  ur("association","a3","uc10"), ur("association","a4","uc7"),
  ur("include","uc2","uc1"), ur("include","uc6","uc7"),
  ur("extend","uc8","uc7","guest is a loyalty program member")],
 [K("uc5",PRE,"Allowed only for a reservation with status CONFIRMED and no existing stay."),
  K("uc4",PRE,"Allowed only if status is PENDING, or CONFIRMED with no stay opened."),
  K("uc3",PRE,"Allowed only for a reservation with status PENDING.")]),
CD([
  C("c1","Hotel",[A("name","String"),A("address","String")],[M("findAvailableRooms","List<Room>",params=[("from","Date"),("to","Date"),("type","RoomType")])]),
  C("c2","Room",[A("number","String"),A("floor","int"),A("status","RoomStatus")],[M("updateStatus",params=[("status","RoomStatus")])]),
  C("c3","RoomType",[A("name","String"),A("nightlyRate","decimal"),A("capacity","int")],[M("updateRate",params=[("rate","decimal")])]),
  C("c4","Guest",[A("id","UUID"),A("fullName","String"),A("email","String"),A("isLoyaltyMember","boolean")]),
  C("c5","Reservation",[A("id","UUID"),A("checkInDate","Date"),A("checkOutDate","Date"),A("status","ReservationStatus")],[M("confirm"),M("cancel"),M("nights","int")]),
  C("c6","Stay",[A("id","UUID"),A("actualCheckIn","DateTime"),A("actualCheckOut","DateTime",nullable=True)],[M("addServiceRequest","ServiceRequest",params=[("description","String"),("price","decimal")]),M("close")]),
  C("c7","Invoice",[A("id","UUID"),A("subtotal","decimal",derived=True),A("discount","decimal",derived=True),A("total","decimal",derived=True)],
      [M("addLine","InvoiceLine",params=[("description","String"),("amount","decimal")]),M("applyLoyaltyDiscount"),M("recalculateTotal","void","package")]),
  C("c8","InvoiceLine",[A("description","String"),A("amount","decimal"),A("createdAt","DateTime")]),
  C("c9","ServiceRequest",[A("id","UUID"),A("description","String"),A("price","decimal"),A("requestedAt","DateTime")]),
  C("c10","Payment",[A("id","UUID"),A("amount","decimal"),A("paidAt","DateTime"),A("gatewayRef","String")]),
  E("c11","RoomStatus",["AVAILABLE","OCCUPIED","CLEANING","MAINTENANCE"]),
  E("c12","ReservationStatus",["PENDING","CONFIRMED","CANCELLED","COMPLETED"])],
 [R("composition","c1","c2","1","1..*","rooms"),
  R("association","c2","c3","0..*","1","type"),
  R("association","c5","c4","0..*","1","guest"),
  R("association","c5","c2","0..*","1","room"),
  R("association","c6","c5","0..1","1","reservation"),
  R("composition","c6","c7","1","1","invoice"),
  R("composition","c7","c8","1","1..*","lines"),
  R("association","c9","c6","0..*","1","stay"),
  R("association","c9","c8","0..1","1","billedAs"),
  R("association","c7","c10","1","0..*","payments"),
  R("dependency","c2","c11"), R("dependency","c5","c12")],
 [K("c5",PRE,"confirm() requires status PENDING; cancel() requires status PENDING, or CONFIRMED with no Stay."),
  K("c5",POST,"confirm() sets status CONFIRMED; cancel() sets CANCELLED; Stay.close() sets the reservation COMPLETED."),
  K("c5",INV,"A Reservation has a Stay only if its status is CONFIRMED or COMPLETED."),
  K("c6",INV,"actualCheckOut is null exactly while the stay is open."),
  K("c6",POST,"Opening a Stay creates its Invoice with one InvoiceLine per night at the room type's nightly rate."),
  K("c9",POST,"addServiceRequest() creates exactly one InvoiceLine with amount = price on the Stay's Invoice."),
  K("c7",DER,"subtotal = sum of line amounts; discount = loyalty discount if applied, else 0; total = subtotal - discount; recalculated by recalculateTotal() after every change and stored as a snapshot."),
  K("c7",PRE,"applyLoyaltyDiscount() is allowed only if the Guest.isLoyaltyMember is true.")])))

# ============ 006 Smart home ============
samples.append(S("sample_006", "smart home IoT", "medium", "bullet list",
"Smart home controller requirements:\n- The homeowner controls devices (smart lights and thermostats) from a mobile app: turn on/off, set brightness for lights, set target temperature for thermostats. Every control command is sent by the controller to the physical device.\n- The homeowner can schedule a device command at a specific time; the controller executes it at that time using the normal device control.\n- The homeowner creates automation rules such as \"if outdoor temperature drops below 15 degrees, set the thermostat to 22 degrees\". A rule has a condition (a metric, a comparison operator and a threshold) and one or more actions, each sending a command to a device. The controller evaluates every enabled rule periodically; only when the condition is true are the rule's actions executed. When a condition refers to the weather, the current weather is retrieved from an external weather service.\n- Every device sends energy readings to the controller periodically; the homeowner views a monthly energy report.\n- Every device has a status: online, offline or error.\n- All devices expose the same control operations through a common interface.",
UCD("Smart Home Controller",
 [act("a1","Homeowner"), act("a2","Weather Service","secondary"), act("a3","Smart Device","secondary")],
 [uc("uc1","Control Device","Send an on/off or setting command to a device."),
  uc("uc2","Schedule Device Command","Register a device command to run at a given time."),
  uc("uc3","Create Automation Rule","Define a condition and actions across devices."),
  uc("uc4","Evaluate Automation Rule","Check an enabled rule's condition."),
  uc("uc5","Execute Rule Actions","Run the actions of a rule whose condition is true."),
  uc("uc6","Retrieve Weather Data","Fetch current outdoor conditions."),
  uc("uc7","Report Energy Reading","Receive a periodic energy reading from a device."),
  uc("uc8","View Energy Report","See monthly energy consumption per device.")],
 [ur("association","a1","uc1"), ur("association","a1","uc2"), ur("association","a1","uc3"), ur("association","a1","uc8"),
  ur("association","a3","uc1"), ur("association","a3","uc7"), ur("association","a2","uc6"),
  ur("include","uc2","uc1"), ur("include","uc5","uc1"),
  ur("extend","uc5","uc4","rule is enabled and its condition is true"),
  ur("extend","uc6","uc4","rule condition refers to the weather")],
 [K("uc4",PRE,"Only rules with isEnabled = true are evaluated."),
  K("uc2",POST,"At the scheduled time the command is executed once through Control Device.")]),
CD([
  I("c1","Controllable",[M("turnOn"),M("turnOff"),M("isOn","boolean")]),
  C("c2","Device",[A("id","UUID","protected"),A("name","String","protected"),A("status","DeviceStatus","protected"),A("isOn","boolean","protected")],
      [M("turnOn"),M("turnOff"),M("isOn","boolean"),M("execute",params=[("command","DeviceCommand"),("value","float")]),M("recordReading",params=[("reading","EnergyReading")]),M("monthlyConsumption","float",params=[("month","int"),("year","int")])],abstract=True),
  C("c3","SmartLight",[A("brightness","int")],[M("setBrightness",params=[("level","int")])]),
  C("c4","Thermostat",[A("targetTemperature","float"),A("currentTemperature","float")],[M("setTarget",params=[("celsius","float")])]),
  C("c5","AutomationRule",[A("id","UUID"),A("name","String"),A("isEnabled","boolean")],[M("evaluate","boolean"),M("executeActions")]),
  C("c6","RuleCondition",[A("metric","String"),A("operator","ComparisonOperator"),A("threshold","float"),A("usesWeather","boolean")],[M("isSatisfied","boolean",params=[("currentValue","float")])]),
  C("c7","RuleAction",[A("command","DeviceCommand"),A("value","float",nullable=True)],[M("apply")]),
  C("c8","ScheduledCommand",[A("id","UUID"),A("runAt","DateTime"),A("command","DeviceCommand"),A("value","float",nullable=True),A("isExecuted","boolean")],[M("execute")]),
  C("c9","EnergyReading",[A("timestamp","DateTime"),A("kilowattHours","float")]),
  E("c10","DeviceStatus",["ONLINE","OFFLINE","ERROR"]),
  E("c11","ComparisonOperator",["LESS_THAN","GREATER_THAN","EQUALS"]),
  E("c12","DeviceCommand",["TURN_ON","TURN_OFF","SET_BRIGHTNESS","SET_TARGET_TEMPERATURE"])],
 [R("realization","c2","c1"),
  R("inheritance","c3","c2"), R("inheritance","c4","c2"),
  R("composition","c5","c6","1","1","condition"),
  R("composition","c5","c7","1","1..*","actions"),
  R("association","c7","c2","0..*","1","target"),
  R("association","c8","c2","0..*","1","target"),
  R("composition","c2","c9","1","0..*","readings"),
  R("dependency","c2","c10"), R("dependency","c6","c11"), R("dependency","c7","c12"), R("dependency","c8","c12")],
 [K("c5",PRE,"evaluate() runs only if isEnabled = true; executeActions() runs only if evaluate() returned true."),
  K("c5",POST,"executeActions() calls apply() on every RuleAction, which calls target.execute(command, value)."),
  K("c8",PRE,"execute() is allowed once, when now >= runAt and isExecuted = false."),
  K("c8",POST,"execute() calls target.execute(command, value) and sets isExecuted = true."),
  K("c7",INV,"SET_BRIGHTNESS requires target to be a SmartLight; SET_TARGET_TEMPERATURE requires a Thermostat; value is null exactly for TURN_ON/TURN_OFF."),
  K("c6",DER,"usesWeather = true when metric is an outdoor weather metric; then currentValue comes from the weather service.")])))

# ============ 007 E-learning ============
samples.append(S("sample_007", "e-learning platform", "large", "prose",
"We are building an online learning platform. Visitors register an account; every registered user has exactly one role at a time (student, instructor or admin), and an admin can change a user's role, suspend a user or delete a user's account. Instructors create courses, organize them into modules, and upload lessons (video or text) into modules at any time after the course is created. A course also contains quizzes made of multiple-choice questions, one of which may be marked as the final quiz, and assignments with a due date. Students browse the course catalog and enroll in a course; a student can enroll in a given course only once. If the course is paid, enrolling requires paying the course fee through a payment gateway, and a coupon code can be applied during payment. Only students with an active enrollment can watch lessons, take quizzes (each attempt records the selected answers and is scored automatically) and submit assignment files. Instructors grade submissions with a score and feedback. When a student passes the final quiz of a course, the enrollment is marked completed and the system issues a certificate for that enrollment. Students and instructors post messages in the course discussion forum. Enrollments have a status: active, completed or cancelled.",
UCD("E-Learning Platform",
 [act("a1","Visitor"), act("a2","Student"), act("a3","Instructor"), act("a4","Admin"), act("a5","Payment Gateway","secondary")],
 [uc("uc1","Register Account","Create a new user account."),
  uc("uc2","Browse Courses","View the course catalog."),
  uc("uc3","Enroll in Course","Join a course as a student."),
  uc("uc4","Pay Course Fee","Pay for a paid course."),
  uc("uc5","Apply Coupon","Apply a coupon code during payment."),
  uc("uc6","Watch Lesson","View a lesson's content."),
  uc("uc7","Take Quiz","Answer quiz questions and get an automatic score."),
  uc("uc8","Submit Assignment","Upload a file for an assignment."),
  uc("uc9","Grade Assignment","Score a submission and give feedback."),
  uc("uc10","Create Course","Set up a course with modules."),
  uc("uc11","Upload Lesson","Add a video or text lesson to a module."),
  uc("uc12","Issue Certificate","Complete the enrollment and generate its certificate."),
  uc("uc13","Post in Forum","Write a message in the course forum."),
  uc("uc14","Manage Users","Suspend, delete or change the role of accounts.")],
 [ur("association","a1","uc1"),
  ur("association","a2","uc2"), ur("association","a2","uc3"), ur("association","a2","uc6"), ur("association","a2","uc7"), ur("association","a2","uc8"), ur("association","a2","uc13"),
  ur("association","a3","uc9"), ur("association","a3","uc10"), ur("association","a3","uc11"), ur("association","a3","uc13"),
  ur("association","a4","uc14"), ur("association","a5","uc4"),
  ur("extend","uc4","uc3","course is paid"),
  ur("extend","uc5","uc4","student enters a coupon code"),
  ur("extend","uc12","uc7","student passes the final quiz of the course")],
 [K("uc3",UNI,"A student can enroll in a given course only once."),
  K("uc6",PRE,"Requires an ACTIVE enrollment of the student in the lesson's course."),
  K("uc7",PRE,"Requires an ACTIVE enrollment of the student in the quiz's course."),
  K("uc8",PRE,"Requires an ACTIVE enrollment of the student in the assignment's course."),
  K("uc12",POST,"The enrollment status becomes COMPLETED, then the certificate is issued."),
  K("uc11",PRE,"Allowed at any time after the course exists; not part of course creation."),
  K("uc14",AUTH,"Only users with role ADMIN.")]),
CD([
  C("c1","User",[A("id","UUID"),A("email","String"),A("passwordHash","String"),A("fullName","String"),A("role","UserRole"),A("isSuspended","boolean"),A("deletedAt","DateTime",nullable=True)],
      [M("suspend"),M("delete"),M("changeRole",params=[("role","UserRole")])]),
  C("c2","Course",[A("id","UUID"),A("title","String"),A("description","String"),A("price","decimal"),A("isPublished","boolean")],[M("isPaid","boolean"),M("publish")]),
  C("c3","Module",[A("id","UUID"),A("title","String"),A("orderIndex","int")],[M("addLesson","Lesson",params=[("title","String"),("contentType","String"),("contentUrl","String")])]),
  C("c4","Lesson",[A("id","UUID"),A("title","String"),A("contentType","String"),A("contentUrl","String"),A("durationMinutes","int",nullable=True)]),
  C("c5","Quiz",[A("id","UUID"),A("title","String"),A("passingScore","int"),A("isFinal","boolean")]),
  C("c6","Question",[A("id","UUID"),A("text","String"),A("options","List<String>"),A("correctOptionIndex","int")]),
  C("c7","QuizAttempt",[A("id","UUID"),A("score","int",derived=True),A("submittedAt","DateTime")],[M("calculateScore"),M("isPassed","boolean")]),
  C("c8","AttemptAnswer",[A("selectedOptionIndex","int"),A("isCorrect","boolean",derived=True)]),
  C("c9","Assignment",[A("id","UUID"),A("title","String"),A("dueDate","Date"),A("maxScore","int")]),
  C("c10","Submission",[A("id","UUID"),A("fileUrl","String"),A("submittedAt","DateTime"),A("score","int",nullable=True),A("feedback","String",nullable=True)],
      [M("grade",params=[("score","int"),("feedback","String")])]),
  C("c11","Enrollment",[A("id","UUID"),A("enrolledAt","DateTime"),A("status","EnrollmentStatus")],[M("complete"),M("cancel")]),
  C("c12","Payment",[A("id","UUID"),A("amount","decimal"),A("paidAt","DateTime"),A("gatewayRef","String")]),
  C("c13","Coupon",[A("code","String"),A("discountPercent","int"),A("expiresAt","Date")],[M("isValid","boolean")]),
  C("c14","Certificate",[A("id","UUID"),A("issuedAt","Date"),A("verificationCode","String")]),
  C("c15","ForumPost",[A("id","UUID"),A("content","String"),A("postedAt","DateTime")]),
  E("c16","UserRole",["STUDENT","INSTRUCTOR","ADMIN"]),
  E("c17","EnrollmentStatus",["ACTIVE","COMPLETED","CANCELLED"])],
 [R("association","c2","c1","0..*","1","instructor"),
  R("composition","c2","c3","1","1..*","modules"),
  R("composition","c3","c4","1","0..*","lessons"),
  R("composition","c2","c5","1","0..*","quizzes"),
  R("composition","c5","c6","1","1..*","questions"),
  R("association","c7","c5","0..*","1","quiz"),
  R("association","c7","c11","0..*","1","enrollment"),
  R("composition","c7","c8","1","1..*","answers"),
  R("association","c8","c6","0..*","1","question"),
  R("composition","c2","c9","1","0..*","assignments"),
  R("association","c10","c9","0..*","1","assignment"),
  R("association","c10","c11","0..*","1","enrollment"),
  R("association","c11","c1","0..*","1","student"),
  R("association","c11","c2","0..*","1","course"),
  R("association","c11","c12","1","0..1","payment"),
  R("association","c12","c13","0..*","0..1","coupon"),
  R("composition","c11","c14","1","0..1","certificate"),
  R("association","c15","c2","0..*","1","course"),
  R("association","c15","c1","0..*","1","author"),
  R("dependency","c1","c16"), R("dependency","c11","c17")],
 [K("c1",AUTH,"suspend(), delete() and changeRole() may be invoked only by a User with role ADMIN."),
  K("c1",POST,"delete() sets deletedAt = now (soft delete); a deleted user cannot log in."),
  K("c2",INV,"instructor.role must be INSTRUCTOR."),
  K("c11",INV,"student.role must be STUDENT; (student, course) is unique."),
  K("c11",INV,"payment is not null if and only if course.isPaid() is true."),
  K("c11",POST,"complete() sets status COMPLETED; it is called when a QuizAttempt on the course's final quiz is passed."),
  K("c7",PRE,"Creating a QuizAttempt requires enrollment.status = ACTIVE and quiz belonging to enrollment.course."),
  K("c7",INV,"One AttemptAnswer per Question of the quiz."),
  K("c7",DER,"calculateScore() sets each answer.isCorrect = (selectedOptionIndex = question.correctOptionIndex) and score = count of correct answers; both are stored as an immutable snapshot at submission."),
  K("c7",DER,"isPassed() = score >= quiz.passingScore."),
  K("c10",PRE,"Creating a Submission requires enrollment.status = ACTIVE and assignment belonging to enrollment.course."),
  K("c14",PRE,"A Certificate is created only after enrollment.complete(), which itself requires a passed QuizAttempt on the course's final quiz (isFinal = true)."),
  K("c5",UNI,"At most one Quiz per Course has isFinal = true."),
  K("c15",AUTH,"author.role must be STUDENT or INSTRUCTOR.")])))

# ============ 008 Hospital ============
samples.append(S("sample_008", "hospital appointment", "medium", "user stories",
"As a patient, I want to register with my personal details so that I can use the clinic's services.\nAs a patient, I want to book an appointment with a doctor in a department by choosing a free time slot so that I get a consultation.\nAs a patient, I want to reschedule or cancel my appointment so that I can adapt to my schedule; a cancelled appointment frees its time slot for other patients.\nAs a receptionist, I want to book, reschedule and cancel appointments on behalf of patients who call the clinic.\nAs a receptionist, I want to manage each doctor's weekly schedule of time slots so that patients can only book real availability.\nAs the system, I want to schedule one SMS reminder for every appointment when it is booked, sent 24 hours before the appointment through an external SMS gateway, and moved when the appointment is rescheduled.\nAs a doctor, I want to view a patient's medical record and add a consultation note after the appointment so that the history is complete.\nAs a doctor, I want to add a prescription to a consultation when medication is needed, listing each medication with dosage and duration.\nEach doctor belongs to one department; a department may temporarily have no doctors. Appointments have a status: scheduled, rescheduled, cancelled, completed. Booking or rescheduling always checks the doctor's availability first.",
UCD("Hospital Appointment System",
 [act("a1","Patient"), act("a2","Receptionist"), act("a3","Doctor"), act("a4","SMS Gateway","secondary")],
 [uc("uc1","Register Patient","Create a patient profile."),
  uc("uc2","Book Appointment","Reserve a free time slot with a doctor."),
  uc("uc3","Reschedule Appointment","Move an appointment to another free slot."),
  uc("uc4","Cancel Appointment","Cancel a scheduled appointment and free its slot."),
  uc("uc5","Check Doctor Availability","Look up free time slots of a doctor."),
  uc("uc6","Manage Doctor Schedule","Define a doctor's weekly time slots."),
  uc("uc7","Send Reminder","Send the SMS 24 hours before the appointment."),
  uc("uc8","View Medical Record","Read a patient's consultation history."),
  uc("uc9","Update Medical Record","Add a consultation note."),
  uc("uc10","Prescribe Medication","Attach a prescription to a consultation.")],
 [ur("association","a1","uc1"), ur("association","a1","uc2"), ur("association","a1","uc3"), ur("association","a1","uc4"),
  ur("association","a2","uc2"), ur("association","a2","uc3"), ur("association","a2","uc4"), ur("association","a2","uc6"),
  ur("association","a3","uc8"), ur("association","a3","uc9"), ur("association","a4","uc7"),
  ur("include","uc2","uc5"), ur("include","uc3","uc5"),
  ur("extend","uc10","uc9","treatment requires medication")],
 [K("uc7",INV,"Exactly one reminder per appointment; it is created at booking and rescheduled with the appointment."),
  K("uc3",PRE,"Allowed only for appointments with status SCHEDULED or RESCHEDULED."),
  K("uc4",POST,"The appointment status becomes CANCELLED and its time slot is free again.")]),
CD([
  C("c1","Patient",[A("id","UUID"),A("fullName","String"),A("dateOfBirth","Date"),A("phone","String"),A("address","String")]),
  C("c2","Doctor",[A("id","UUID"),A("fullName","String"),A("specialty","String")],[M("freeSlots","List<TimeSlot>",params=[("date","Date")])]),
  C("c3","Department",[A("id","UUID"),A("name","String")]),
  C("c4","TimeSlot",[A("id","UUID"),A("startTime","DateTime"),A("endTime","DateTime")],[M("isFree","boolean")]),
  C("c5","Appointment",[A("id","UUID"),A("status","AppointmentStatus"),A("createdAt","DateTime")],
      [M("reschedule",params=[("newSlot","TimeSlot")]),M("cancel"),M("complete")]),
  C("c6","Reminder",[A("HOURS_BEFORE","int","public",static=True,default="24"),A("id","UUID"),A("sendAt","DateTime",derived=True),A("isSent","boolean")],[M("send")]),
  C("c7","MedicalRecord",[A("id","UUID"),A("bloodType","String",nullable=True),A("allergies","String",nullable=True)],[M("addConsultation","Consultation",params=[("appointment","Appointment"),("diagnosis","String"),("notes","String")])]),
  C("c8","Consultation",[A("id","UUID"),A("date","Date"),A("diagnosis","String"),A("notes","String")],[M("addPrescription","Prescription")]),
  C("c9","Prescription",[A("id","UUID"),A("issuedAt","Date")],[M("addItem","PrescriptionItem",params=[("medication","Medication"),("dosage","String"),("durationDays","int")])]),
  C("c10","PrescriptionItem",[A("dosage","String"),A("durationDays","int"),A("instructions","String",nullable=True)]),
  C("c11","Medication",[A("id","UUID"),A("name","String"),A("unit","String")]),
  E("c12","AppointmentStatus",["SCHEDULED","RESCHEDULED","CANCELLED","COMPLETED"])],
 [R("aggregation","c3","c2","1","0..*","doctors"),
  R("composition","c2","c4","1","0..*","schedule"),
  R("association","c5","c1","0..*","1","patient"),
  R("association","c5","c2","0..*","1","doctor"),
  R("association","c5","c4","0..*","1","slot"),
  R("composition","c5","c6","1","1","reminder"),
  R("composition","c1","c7","1","1","record"),
  R("composition","c7","c8","1","0..*","consultations"),
  R("association","c8","c5","0..1","1","appointment"),
  R("composition","c8","c9","1","0..1","prescription"),
  R("composition","c9","c10","1","1..*","items"),
  R("association","c10","c11","0..*","1","medication"),
  R("dependency","c5","c12")],
 [K("c4",UNI,"A TimeSlot has at most one Appointment with status SCHEDULED or RESCHEDULED; cancelled and completed appointments keep their slot link as history."),
  K("c4",DER,"isFree() = no Appointment with status SCHEDULED or RESCHEDULED references this slot and startTime > now."),
  K("c5",INV,"slot.doctor must equal doctor."),
  K("c5",PRE,"reschedule() requires status SCHEDULED or RESCHEDULED and newSlot.isFree(); cancel() requires SCHEDULED or RESCHEDULED; complete() requires SCHEDULED or RESCHEDULED and slot.startTime <= now."),
  K("c5",POST,"reschedule() sets slot = newSlot, status = RESCHEDULED and recomputes reminder.sendAt; cancel() sets CANCELLED; complete() sets COMPLETED."),
  K("c6",DER,"sendAt = appointment.slot.startTime - HOURS_BEFORE hours; recomputed whenever the slot changes."),
  K("c6",PRE,"send() is allowed only if isSent = false and appointment.status is SCHEDULED or RESCHEDULED."),
  K("c8",PRE,"appointment.status must be COMPLETED and appointment.patient must own this MedicalRecord.")])))

# ============ 009 Ride hailing ============
samples.append(S("sample_009", "ride hailing", "large", "bullet list",
"Ride-hailing app requirements:\n- Users are riders, drivers or admins and share a common account (name, phone, email).\n- A driver registers with exactly one vehicle (plate, model, color) and uploads exactly one document of each required type: driving license, insurance and vehicle registration. Each document has a status pending, approved or rejected; an admin verifies the documents. Only drivers whose three documents are approved may go online and accept requests.\n- A rider requests a ride by entering a pickup location and a drop-off location; the system estimates the fare using an external map service before the request is confirmed. The request is then dispatched to nearby online drivers.\n- One driver accepts the request, which marks the request accepted and creates a trip in one step. Requests have a status: pending, accepted, cancelled, expired. The rider can track the driver's location on the map (provided by the map service) until pickup.\n- The rider can cancel a pending request. Either the rider or the driver can cancel an accepted trip before pickup; cancelling the trip also cancels the request.\n- When the driver completes the trip the final fare (base + distance + time) is computed; the rider then pays it with a chosen payment method. Card and wallet payments are processed through the payment gateway; a cash payment is confirmed by the driver in the app. A promo code can be applied to the payment.\n- After the trip is completed both rider and driver can rate each other (1-5 stars with an optional comment).\n- Riders and drivers can view their trip history.\n- Trip statuses: accepted, in_progress, completed, cancelled.",
UCD("Ride-Hailing System",
 [act("a1","Rider"), act("a2","Driver"), act("a3","Admin"), act("a4","Map Service","secondary"), act("a5","Payment Gateway","secondary")],
 [uc("uc1","Request Ride","Enter pickup and drop-off to request a ride."),
  uc("uc2","Estimate Fare","Compute an estimated fare from route data."),
  uc("uc3","Notify Nearby Drivers","Dispatch the request to online drivers close to the pickup."),
  uc("uc4","Accept Ride","Accept a pending ride request, creating a trip."),
  uc("uc5","Track Driver Location","See the driver's live position."),
  uc("uc6","Cancel Ride","Cancel a pending request or an accepted trip before pickup."),
  uc("uc7","Complete Ride","Finish the trip."),
  uc("uc8","Calculate Final Fare","Compute base + distance + time fare."),
  uc("uc9","Pay Fare","Pay the final fare with a payment method."),
  uc("uc10","Process Gateway Payment","Charge a card or wallet through the payment gateway."),
  uc("uc11","Confirm Cash Payment","Driver confirms cash received."),
  uc("uc12","Apply Promo Code","Apply a discount to the payment."),
  uc("uc13","Rate Trip","Rate the other party after the trip."),
  uc("uc14","View Trip History","List past trips."),
  uc("uc15","Register as Driver","Sign up with a vehicle and upload documents."),
  uc("uc16","Verify Driver Documents","Approve or reject uploaded documents.")],
 [ur("association","a1","uc1"), ur("association","a1","uc5"), ur("association","a1","uc6"), ur("association","a1","uc9"), ur("association","a1","uc13"), ur("association","a1","uc14"),
  ur("association","a2","uc3"), ur("association","a2","uc4"), ur("association","a2","uc6"), ur("association","a2","uc7"), ur("association","a2","uc11"), ur("association","a2","uc13"), ur("association","a2","uc14"), ur("association","a2","uc15"),
  ur("association","a3","uc16"), ur("association","a4","uc2"), ur("association","a4","uc5"), ur("association","a5","uc10"),
  ur("include","uc1","uc2"), ur("include","uc1","uc3"), ur("include","uc7","uc8"),
  ur("extend","uc10","uc9","payment method is card or wallet"),
  ur("extend","uc11","uc9","payment method is cash"),
  ur("extend","uc12","uc9","rider enters a valid promo code")],
 [K("uc9",PRE,"Allowed only after the trip status is COMPLETED."),
  K("uc6",PRE,"Rider: request PENDING, or trip ACCEPTED before pickup. Driver: trip ACCEPTED before pickup."),
  K("uc13",PRE,"Allowed only when the trip status is COMPLETED; each party rates the other at most once per trip."),
  K("uc4",PRE,"Driver is online, all three documents are APPROVED, and the request is PENDING."),
  K("uc4",POST,"Request status becomes ACCEPTED and a Trip with status ACCEPTED is created atomically.")]),
CD([
  C("c1","User",[A("id","UUID","protected"),A("name","String","protected"),A("phone","String","protected"),A("email","String","protected")],[],abstract=True),
  C("c2","Rider",[A("defaultPaymentMethod","PaymentMethod")]),
  C("c3","Driver",[A("isOnline","boolean"),A("currentLocation","Location",nullable=True)],[M("goOnline"),M("goOffline"),M("isVerified","boolean"),M("acceptRequest","Trip",params=[("request","RideRequest")])]),
  C("c4","Admin",[],[M("verifyDocument",params=[("document","DriverDocument"),("approved","boolean")])]),
  C("c5","Vehicle",[A("plate","String"),A("model","String"),A("color","String")]),
  C("c6","DriverDocument",[A("id","UUID"),A("type","DocumentType"),A("fileUrl","String"),A("status","DocumentStatus")]),
  C("c7","Location",[A("latitude","double"),A("longitude","double"),A("address","String",nullable=True)]),
  C("c8","RideRequest",[A("id","UUID"),A("requestedAt","DateTime"),A("estimatedFare","decimal"),A("status","RideRequestStatus")],[M("cancel"),M("expire")]),
  C("c9","Trip",[A("id","UUID"),A("startedAt","DateTime",nullable=True),A("completedAt","DateTime",nullable=True),A("distanceKm","double",nullable=True),A("status","TripStatus")],[M("start"),M("complete"),M("cancel")]),
  C("c10","Fare",[A("PER_KM_RATE","decimal","public",static=True,default="0.80"),A("PER_MINUTE_RATE","decimal","public",static=True,default="0.20"),A("baseAmount","decimal"),A("distanceAmount","decimal",derived=True),A("timeAmount","decimal",derived=True)],[M("total","decimal")]),
  C("c11","Payment",[A("id","UUID"),A("amount","decimal"),A("method","PaymentMethod"),A("paidAt","DateTime"),A("gatewayRef","String",nullable=True)]),
  C("c12","PromoCode",[A("code","String"),A("discountPercent","int"),A("expiresAt","Date")],[M("isValid","boolean")]),
  C("c13","Rating",[A("stars","int"),A("comment","String",nullable=True),A("createdAt","DateTime")]),
  E("c14","RideRequestStatus",["PENDING","ACCEPTED","CANCELLED","EXPIRED"]),
  E("c15","TripStatus",["ACCEPTED","IN_PROGRESS","COMPLETED","CANCELLED"]),
  E("c16","PaymentMethod",["CASH","CARD","WALLET"]),
  E("c17","DocumentType",["DRIVING_LICENSE","INSURANCE","VEHICLE_REGISTRATION"]),
  E("c18","DocumentStatus",["PENDING","APPROVED","REJECTED"])],
 [R("inheritance","c2","c1"), R("inheritance","c3","c1"), R("inheritance","c4","c1"),
  R("association","c3","c5","1","1","vehicle"),
  R("composition","c3","c6","1","3","documents"),
  R("association","c8","c2","0..*","1","rider"),
  R("association","c8","c7","0..*","1","pickup"),
  R("association","c8","c7","0..*","1","dropoff"),
  R("association","c9","c8","0..1","1","request"),
  R("association","c9","c3","0..*","1","driver"),
  R("composition","c9","c10","1","0..1","fare"),
  R("association","c10","c11","1","0..1","payment"),
  R("association","c11","c12","0..*","0..1","promo"),
  R("composition","c9","c13","1","0..2","ratings"),
  R("association","c13","c1","0..*","1","rater"),
  R("association","c13","c1","0..*","1","ratedUser"),
  R("dependency","c2","c16"), R("dependency","c8","c14"), R("dependency","c9","c15"), R("dependency","c11","c16"),
  R("dependency","c6","c17"), R("dependency","c6","c18")],
 [K("c6",UNI,"A Driver has exactly one DriverDocument per DocumentType."),
  K("c3",DER,"isVerified() = all three documents have status APPROVED."),
  K("c3",PRE,"goOnline() requires isVerified(); acceptRequest() requires isOnline, isVerified() and request.status = PENDING."),
  K("c3",POST,"acceptRequest() atomically sets request.status = ACCEPTED and creates a Trip with status ACCEPTED for this driver."),
  K("c8",PRE,"cancel() is allowed only while status is PENDING; expire() only while PENDING."),
  K("c9",PRE,"start() requires ACCEPTED; cancel() requires ACCEPTED (before start()); complete() requires IN_PROGRESS."),
  K("c9",POST,"cancel() sets status CANCELLED and request.status CANCELLED; complete() sets completedAt, distanceKm and creates the Fare."),
  K("c9",INV,"A Trip exists only if request.status is ACCEPTED or CANCELLED; a RideRequest has at most one Trip."),
  K("c10",DER,"distanceAmount = PER_KM_RATE * trip.distanceKm; timeAmount = PER_MINUTE_RATE * minutes between startedAt and completedAt; total() = baseAmount + distanceAmount + timeAmount; amounts are stored as a snapshot at completion."),
  K("c11",PRE,"Creating a Payment requires trip.status = COMPLETED; gatewayRef is not null exactly when method is CARD or WALLET."),
  K("c13",PRE,"Creating a Rating requires trip.status = COMPLETED."),
  K("c13",INV,"1 <= stars <= 5; rater != ratedUser; {rater, ratedUser} = {trip.request.rider, trip.driver}; at most one Rating per rater per Trip.")])))

# ============ 010 Gym ============
samples.append(S("sample_010", "gym membership", "medium", "prose",
"A fitness center wants to replace its paper records. People become members by purchasing a membership plan (monthly, quarterly or yearly) at the front desk or online; a membership has a start date, an end date and a status of active, expired or frozen. Front desk staff can freeze an active membership at a member's request (for example during travel) and unfreeze it later; the end date is pushed back by the number of days the membership was frozen. Members check in at the entrance by scanning their card, and every successful check-in is recorded with its time; if the membership has expired, the front desk staff renews it before the member is allowed in, which extends the end date by the plan duration and makes the membership active again. Trainers run group classes (yoga, spinning, boxing) with a positive fixed capacity and a schedule that trainers manage themselves. Members book a place in a class, may not hold two bookings for the same class, and can cancel a booking up to one hour before the class starts; a cancelled booking frees its place.",
UCD("Gym Membership System",
 [act("a1","Member"), act("a2","Front Desk Staff"), act("a3","Trainer")],
 [uc("uc1","Purchase Membership","Buy a membership plan."),
  uc("uc2","Check In","Enter the gym by scanning the member card."),
  uc("uc3","Renew Membership","Extend an expired membership."),
  uc("uc4","Freeze Membership","Pause an active membership."),
  uc("uc5","Unfreeze Membership","Resume a frozen membership."),
  uc("uc6","Book Class","Reserve a place in a group class."),
  uc("uc7","Cancel Class Booking","Release a booked place before the class starts."),
  uc("uc8","Manage Class Schedule","Create and update group classes.")],
 [ur("association","a1","uc1"), ur("association","a1","uc2"), ur("association","a1","uc6"), ur("association","a1","uc7"),
  ur("association","a2","uc1"), ur("association","a2","uc3"), ur("association","a2","uc4"), ur("association","a2","uc5"), ur("association","a3","uc8"),
  ur("extend","uc3","uc2","membership has expired")],
 [K("uc7",PRE,"Allowed only if now <= class start time - 1 hour."),
  K("uc6",PRE,"Allowed only if the class has a free place and the member has no active booking for it."),
  K("uc2",PRE,"Entry is granted and recorded only if the membership status is ACTIVE."),
  K("uc4",PRE,"Allowed only for a membership with status ACTIVE."),
  K("uc5",PRE,"Allowed only for a membership with status FROZEN.")]),
CD([
  C("c1","Member",[A("id","UUID"),A("fullName","String"),A("cardNumber","String"),A("phone","String")],[M("hasActiveMembership","boolean"),M("checkIn","CheckInRecord")]),
  C("c2","MembershipPlan",[A("name","String"),A("durationMonths","int"),A("price","decimal")]),
  C("c3","Membership",[A("id","UUID"),A("startDate","Date"),A("endDate","Date"),A("status","MembershipStatus"),A("frozenAt","Date",nullable=True)],
      [M("renew",params=[("plan","MembershipPlan")]),M("isExpired","boolean"),M("freeze"),M("unfreeze")]),
  C("c4","CheckInRecord",[A("id","UUID"),A("checkedInAt","DateTime")]),
  C("c5","Trainer",[A("id","UUID"),A("fullName","String"),A("specialty","String")]),
  C("c6","GymClass",[A("id","UUID"),A("name","String"),A("startTime","DateTime"),A("capacity","int")],[M("activeBookings","int"),M("hasFreePlace","boolean")]),
  C("c7","ClassBooking",[A("id","UUID"),A("bookedAt","DateTime"),A("isCancelled","boolean"),A("cancelledAt","DateTime",nullable=True)],[M("cancel")]),
  E("c8","MembershipStatus",["ACTIVE","EXPIRED","FROZEN"])],
 [R("association","c3","c1","0..*","1","member"),
  R("association","c3","c2","0..*","1","plan"),
  R("composition","c1","c4","1","0..*","checkIns"),
  R("association","c6","c5","0..*","1","trainer"),
  R("association","c7","c1","0..*","1","member"),
  R("association","c7","c6","0..*","1","class"),
  R("dependency","c3","c8")],
 [K("c1",DER,"hasActiveMembership() = some Membership of this member has status ACTIVE."),
  K("c1",PRE,"checkIn() fails without creating a CheckInRecord unless hasActiveMembership() is true."),
  K("c3",DER,"isExpired() = today > endDate; a membership with status ACTIVE becomes EXPIRED when isExpired() is true; a FROZEN membership never expires."),
  K("c3",PRE,"renew() requires status EXPIRED; freeze() requires ACTIVE; unfreeze() requires FROZEN."),
  K("c3",POST,"renew(plan) sets endDate = max(endDate, today) + plan.durationMonths and status ACTIVE; freeze() sets status FROZEN and frozenAt = today; unfreeze() sets endDate = endDate + (today - frozenAt), frozenAt = null and status ACTIVE."),
  K("c6",INV,"capacity > 0."),
  K("c6",DER,"activeBookings() = count of bookings with isCancelled = false; hasFreePlace() = activeBookings() < capacity."),
  K("c7",PRE,"cancel() is allowed only if isCancelled = false and now <= class.startTime - 1 hour."),
  K("c7",POST,"cancel() sets isCancelled = true and cancelledAt = now."),
  K("c7",UNI,"A Member has at most one ClassBooking with isCancelled = false per GymClass.")])))

# ---------------- lint v1.1 ----------------
MULT = re.compile(r"^(\d+|\*)(\.\.(\d+|\*))?$")
ID_RE = {"actor": r"^a\d+$", "uc": r"^uc\d+$", "class": r"^c\d+$", "ucrel": r"^r\d+$", "clrel": r"^e\d+$", "con": r"^k\d+$", "sample": r"^sample_\d{3}$"}
PASCAL, CAMEL, UPPER = re.compile(r"^[A-Z][A-Za-z0-9]*$"), re.compile(r"^[a-z][A-Za-z0-9]*$"), re.compile(r"^[A-Z][A-Z0-9_]*$")
VIS = {"public","private","protected","package"}
UC_REL, CL_REL, MULT_REL = {"association","include","extend","generalization"}, {"association","aggregation","composition","inheritance","realization","dependency"}, {"association","aggregation","composition"}
CATS = {PRE, POST, INV, DER, UNI, AUTH}
SIZES, STYLES, LANGS = {"small","medium","large"}, {"prose","bullet list","user stories"}, {"en","vi"}
KEYS = {
 "sample": {"schemaVersion","id","domain","size","language","style","requirements","usecase","class"},
 "ucd": {"schemaVersion","system","actors","useCases","relations","constraints"},
 "actor": {"id","name","kind"}, "uc": {"id","name","description"},
 "ucrel": {"id","type","from","to","condition"}, "con": {"id","target","category","text"},
 "cd": {"schemaVersion","classes","relations","constraints"},
 "class": {"id","name","kind","isAbstract","attributes","methods","literals"},
 "attr": {"name","type","visibility","isStatic","isNullable","isDerived","defaultValue"},
 "method": {"name","returnType","visibility","isStatic","params"}, "param": {"name","type"},
 "clrel": {"id","type","from","to","fromMultiplicity","toMultiplicity","label"},
}

def mult_ok(m):
    if not MULT.match(m): return False
    lo, _, hi = m.partition("..")
    if not hi: return True
    if lo == "*": return False
    return hi == "*" or int(lo) <= int(hi)

def lint(s):
    errs = []
    E_ = errs.append
    def keys(obj, kind, where):
        extra = set(obj) - KEYS[kind]
        if extra: E_(f"{where}: unknown keys {sorted(extra)}")
    def idf(v, kind, where):
        if not isinstance(v, str) or not re.match(ID_RE[kind], v): E_(f"{where}: bad id format {v!r}")
    def boolf(obj, k, where):
        if k in obj and not isinstance(obj[k], bool): E_(f"{where}: {k} must be boolean")
    def norm(n): return n.strip().lower()

    keys(s, "sample", "sample")
    if s.get("schemaVersion") != SCHEMA_VERSION: E_("sample schemaVersion")
    idf(s.get("id"), "sample", "sample")
    if s.get("size") not in SIZES: E_("bad size"); 
    if s.get("style") not in STYLES: E_("bad style")
    if s.get("language") not in LANGS: E_("bad language")
    if not s.get("requirements","").strip(): E_("empty requirements")

    # ---- use case diagram
    u = s["usecase"]; keys(u, "ucd", "usecase")
    if u.get("schemaVersion") != SCHEMA_VERSION: E_("usecase schemaVersion")
    ids, names = {}, set()
    for a in u["actors"]:
        keys(a, "actor", f"actor {a.get('id')}"); idf(a.get("id"), "actor", "actor")
        if a["id"] in ids: E_("dup actor id " + a["id"])
        if norm(a["name"]) in names: E_("dup actor name " + a["name"])
        if a["kind"] not in ("primary","secondary"): E_("bad actor kind " + a["id"])
        ids[a["id"]] = "actor"; names.add(norm(a["name"]))
    for x in u["useCases"]:
        keys(x, "uc", f"uc {x.get('id')}"); idf(x.get("id"), "uc", "uc")
        if x["id"] in ids: E_("dup uc id " + x["id"])
        if norm(x["name"]) in names: E_("dup uc name " + x["name"])
        if not x.get("description","").strip(): E_("uc empty description " + x["id"])
        ids[x["id"]] = "uc"; names.add(norm(x["name"]))
    rids = set()
    for r in u["relations"]:
        keys(r, "ucrel", f"ucrel {r.get('id')}"); idf(r.get("id"), "ucrel", "ucrel")
        if r.get("id") in rids: E_(f"dup uc rel id {r['id']}")
        rids.add(r.get("id"))
        if r["type"] not in UC_REL: E_(f"bad uc rel type {r}")
        f, t = ids.get(r["from"]), ids.get(r["to"])
        if not f or not t: E_(f"uc rel missing endpoint {r}"); continue
        if r["from"] == r["to"]: E_(f"uc self relation {r}")
        if r["type"] == "association" and {f, t} != {"actor","uc"}: E_(f"assoc must be actor-uc {r}")
        if r["type"] in ("include","extend") and (f, t) != ("uc","uc"): E_(f"{r['type']} must be uc-uc {r}")
        if r["type"] == "extend" and not r.get("condition","").strip(): E_(f"extend without condition {r}")
        if r["type"] != "extend" and "condition" in r: E_(f"condition only on extend {r}")
        if r["type"] == "generalization" and f != t: E_(f"generalization must be same kind {r}")
    linked = {r["to"] if ids.get(r["to"]) == "uc" else r["from"] for r in u["relations"] if r["type"] == "association"}
    changed = True
    while changed:
        changed = False
        for r in u["relations"]:
            if r["type"] in ("include","extend"):
                for a, b in ((r["from"], r["to"]), (r["to"], r["from"])):
                    if a in linked and b not in linked: linked.add(b); changed = True
    for x in u["useCases"]:
        if x["id"] not in linked: E_("uc without actor " + x["name"])
    kids = set()
    for k in u.get("constraints", []):
        keys(k, "con", f"uc constraint {k.get('id')}"); idf(k.get("id"), "con", "uc constraint")
        if k.get("id") in kids: E_(f"dup uc constraint id {k['id']}")
        kids.add(k.get("id"))
        if k.get("category") not in CATS: E_(f"bad constraint category {k}")
        if not k.get("text","").strip(): E_(f"empty constraint text {k}")
        if k["target"] not in ids and k["target"] not in rids: E_(f"uc constraint bad target {k}")

    # ---- class diagram
    c = s["class"]; keys(c, "cd", "class")
    if c.get("schemaVersion") != SCHEMA_VERSION: E_("class schemaVersion")
    cids, cnames = {}, set()
    for k in c["classes"]:
        keys(k, "class", f"class {k.get('id')}"); idf(k.get("id"), "class", "class")
        if k["id"] in cids: E_("dup class id " + k["id"])
        if norm(k["name"]) in cnames: E_("dup class name " + k["name"])
        if not PASCAL.match(k["name"]): E_("class name not PascalCase " + k["name"])
        cids[k["id"]] = k; cnames.add(norm(k["name"]))
        if k["kind"] not in ("class","interface","enum"): E_("bad kind " + k["name"])
        boolf(k, "isAbstract", k["name"])
        if k["kind"] == "enum":
            if k["attributes"] or k["methods"] or not k.get("literals"): E_("enum must have only literals " + k["name"])
            if k["isAbstract"]: E_("enum cannot be abstract " + k["name"])
            lits = k.get("literals", [])
            if len(set(lits)) != len(lits): E_("dup literal in " + k["name"])
            for l in lits:
                if not UPPER.match(l): E_(f"literal not UPPER_SNAKE_CASE {k['name']}.{l}")
        elif "literals" in k: E_("literals only on enum " + k["name"])
        if k["kind"] == "interface" and (k["attributes"] or not k["isAbstract"]): E_("interface: no attributes, isAbstract=true " + k["name"])
        seen = set()
        for a in k["attributes"]:
            w = f"{k['name']}.{a.get('name')}"; keys(a, "attr", w)
            if a["visibility"] not in VIS: E_(f"bad visibility {w}")
            if not a.get("type","").strip(): E_(f"empty type {w}")
            for b in ("isStatic","isNullable","isDerived"): boolf(a, b, w)
            if a.get("isStatic"):
                if not UPPER.match(a["name"]): E_(f"static attribute not UPPER_SNAKE_CASE {w}")
                if "defaultValue" not in a: E_(f"static attribute without defaultValue {w}")
            else:
                if not CAMEL.match(a["name"]): E_(f"attribute not camelCase {w}")
                if "defaultValue" in a: E_(f"defaultValue only on static attributes {w}")
            if a.get("isDerived") and a.get("isNullable"): E_(f"derived attribute cannot be nullable {w}")
            if a["name"] in seen: E_(f"dup attribute {w}")
            seen.add(a["name"])
        sigs = set()
        for m in k["methods"]:
            w = f"{k['name']}.{m.get('name')}()"; keys(m, "method", w)
            if m["visibility"] not in VIS: E_(f"bad visibility {w}")
            if not CAMEL.match(m["name"]): E_(f"method not camelCase {w}")
            if not m.get("returnType","").strip(): E_(f"empty returnType {w}")
            boolf(m, "isStatic", w)
            pnames = set()
            for p in m["params"]:
                keys(p, "param", w)
                if not CAMEL.match(p["name"]): E_(f"param not camelCase {w} {p['name']}")
                if not p.get("type","").strip(): E_(f"empty param type {w}")
                if p["name"] in pnames: E_(f"dup param {w} {p['name']}")
                pnames.add(p["name"])
            sig = (m["name"], tuple(p["type"] for p in m["params"]))
            if sig in sigs: E_(f"dup method signature {w}")
            sigs.add(sig)
    enum_names = {k["name"]: k["id"] for k in c["classes"] if k["kind"] == "enum"}
    rids = set(); pairs = {}; deps = set()
    for r in c["relations"]:
        keys(r, "clrel", f"clrel {r.get('id')}"); idf(r.get("id"), "clrel", "clrel")
        if r.get("id") in rids: E_(f"dup class rel id {r['id']}")
        rids.add(r.get("id"))
        if r["type"] not in CL_REL: E_(f"bad class rel type {r}")
        if r["from"] not in cids or r["to"] not in cids: E_(f"class rel missing endpoint {r}"); continue
        if r["from"] == r["to"]: E_(f"class self relation {r}")
        has_m = "fromMultiplicity" in r or "toMultiplicity" in r
        if r["type"] in MULT_REL:
            if "fromMultiplicity" not in r or "toMultiplicity" not in r: E_(f"{r['type']} needs both multiplicities {r}")
            for m in ("fromMultiplicity","toMultiplicity"):
                if m in r and not mult_ok(r[m]): E_(f"bad multiplicity {r}")
            if r["type"] == "composition" and r.get("fromMultiplicity") not in ("1","0..1"): E_(f"composition whole side must be 1 or 0..1 {r}")
            if cids[r["from"]]["kind"] == "enum" or cids[r["to"]]["kind"] == "enum": E_(f"enum cannot take part in {r['type']} {r}")
        elif has_m: E_(f"{r['type']} must not have multiplicity {r}")
        if r["type"] == "realization":
            if cids[r["to"]]["kind"] != "interface": E_(f"realization target not interface {r}")
            if cids[r["from"]]["kind"] != "class": E_(f"realization source must be a class {r}")
        if r["type"] == "inheritance" and (cids[r["to"]]["kind"] != cids[r["from"]]["kind"] or cids[r["from"]]["kind"] == "enum"): E_(f"inheritance only class-class or interface-interface {r}")
        if r["type"] == "dependency" and cids[r["to"]]["kind"] == "enum":
            used = {a["type"] for a in cids[r["from"]]["attributes"]}
            if cids[r["to"]]["name"] not in used: E_(f"enum dependency without attribute usage {r}")
            deps.add((r["from"], r["to"]))
        pairs.setdefault((r["from"], r["to"], r["type"]), []).append(r.get("label"))
    for k in c["classes"]:
        for a in k["attributes"]:
            if a["type"] in enum_names and (k["id"], enum_names[a["type"]]) not in deps:
                E_(f"enum attribute without dependency {k['name']}.{a['name']}: {a['type']}")
    for (f, t, ty), labels in pairs.items():
        if len(labels) > 1 and (None in labels or len(set(labels)) != len(labels)):
            E_(f"multiple {ty} edges {f}->{t} need distinct labels")
    parents = {}
    for r in c["relations"]:
        if r["type"] == "inheritance": parents.setdefault(r["from"], []).append(r["to"])
    def cyc(n, seen): return n in seen or any(cyc(p, seen | {n}) for p in parents.get(n, []))
    for n in parents:
        if cyc(n, set()): E_("inheritance cycle at " + n)
    kids = set()
    for k in c.get("constraints", []):
        keys(k, "con", f"class constraint {k.get('id')}"); idf(k.get("id"), "con", "class constraint")
        if k.get("id") in kids: E_(f"dup class constraint id {k['id']}")
        kids.add(k.get("id"))
        if k.get("category") not in CATS: E_(f"bad constraint category {k}")
        if not k.get("text","").strip(): E_(f"empty constraint text {k}")
        if k["target"] not in cids and k["target"] not in rids: E_(f"class constraint bad target {k}")
    return errs

def dumps(obj): return json.dumps(obj, indent=2, ensure_ascii=False) + "\n"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output-dir", default=HERE)
    ap.add_argument("--check", action="store_true", help="lint and compare with canonical files; never write")
    args = ap.parse_args()
    out = args.output_dir
    total = 0
    for s in samples:
        e = lint(s)
        total += len(e)
        print(s["id"], s["size"], f"UC={len(s['usecase']['useCases'])} classes={len(s['class']['classes'])}",
              f"constraints={len(s['usecase']['constraints'])}+{len(s['class']['constraints'])}", "OK" if not e else "")
        for x in e: print("   ERROR", x)
    if len({s["id"] for s in samples}) != len(samples): print("ERROR dup sample id"); total += 1
    if total:
        print(f"\n{total} lint error(s) — nothing written."); sys.exit(1)
    if args.check:
        drift = 0
        for s in samples:
            p = os.path.join(out, s["id"] + ".json")
            try:
                with open(p, encoding="utf-8") as fh: cur = fh.read()
            except FileNotFoundError:
                cur = None
            if cur != dumps(s): print("DRIFT", p); drift += 1
        p = os.path.join(out, "samples.jsonl")
        try:
            with open(p, encoding="utf-8") as fh: cur = fh.read()
        except FileNotFoundError:
            cur = None
        if cur != "".join(json.dumps(s, ensure_ascii=False) + "\n" for s in samples): print("DRIFT", p); drift += 1
        print("check: OK" if not drift else f"check: {drift} file(s) drift"); sys.exit(1 if drift else 0)
    os.makedirs(out, exist_ok=True)
    for s in samples:
        with open(os.path.join(out, s["id"] + ".json"), "w", encoding="utf-8") as fh: fh.write(dumps(s))
    with open(os.path.join(out, "samples.jsonl"), "w", encoding="utf-8") as fh:
        for s in samples: fh.write(json.dumps(s, ensure_ascii=False) + "\n")
    print(f"\nwrote {len(samples)} samples to {out}")

if __name__ == "__main__":
    main()

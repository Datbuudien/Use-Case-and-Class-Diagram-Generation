import json, re, os

def A(name, type_, vis="private", static=False):
    d={"name":name,"type":type_,"visibility":vis}
    if static: d["isStatic"]=True
    return d
def M(name, ret="void", vis="public", params=None):
    return {"name":name,"returnType":ret,"visibility":vis,"params":[{"name":n,"type":t} for n,t in (params or [])]}
def C(id_, name, attrs=(), methods=(), kind="class", abstract=False):
    return {"id":id_,"name":name,"kind":kind,"isAbstract":abstract,"attributes":list(attrs),"methods":list(methods)}
def I(id_, name, methods=()):
    return {"id":id_,"name":name,"kind":"interface","isAbstract":True,"attributes":[],"methods":list(methods)}
def E(id_, name, literals):
    return {"id":id_,"name":name,"kind":"enum","isAbstract":False,"attributes":[],"methods":[],"literals":list(literals)}
def R(type_, f, t, fm=None, tm=None, label=None):
    d={"type":type_,"from":f,"to":t}
    if fm is not None: d["fromMultiplicity"]=fm
    if tm is not None: d["toMultiplicity"]=tm
    if label: d["label"]=label
    return d
def act(id_, name, kind="primary"): return {"id":id_,"name":name,"kind":kind}
def uc(id_, name, desc): return {"id":id_,"name":name,"description":desc}
def ur(type_, f, t, cond=None):
    d={"type":type_,"from":f,"to":t}
    if cond: d["condition"]=cond
    return d

samples=[]

# ---------- 1 Library (small, prose)
samples.append({
 "id":"sample_001","domain":"library management","size":"small","language":"en","style":"prose",
 "requirements":"The city library needs a system to manage book lending. Members can search the catalog by title, author or ISBN, and borrow physical copies of books. A member may borrow a copy for 14 days and return it at the front desk. Each book title can have several physical copies, and every copy has its own barcode. When a copy is returned after its due date, the member must pay a late fee before the return is completed. Librarians maintain the catalog: they add new titles, register new copies and remove damaged ones. Librarians also process returns on behalf of members. The system must track every loan with its borrow date, due date, return date and status (active, returned or overdue).",
 "usecase":{
  "system":{"name":"Library Management System"},
  "actors":[act("a1","Member"),act("a2","Librarian")],
  "useCases":[
   uc("uc1","Search Catalog","Find books by title, author or ISBN."),
   uc("uc2","Borrow Book","Check out an available copy for 14 days."),
   uc("uc3","Return Book","Record the return of a borrowed copy."),
   uc("uc4","Pay Late Fee","Pay the fine for an overdue copy."),
   uc("uc5","Manage Catalog","Add, update or remove titles and copies.")],
  "relations":[ur("association","a1","uc1"),ur("association","a1","uc2"),ur("association","a1","uc3"),
   ur("association","a2","uc3"),ur("association","a2","uc5"),
   ur("include","uc2","uc1"),ur("extend","uc4","uc3","copy is returned after its due date")]},
 "class":{
  "classes":[
   C("c1","Member",[A("id","UUID"),A("name","String"),A("email","String"),A("joinedAt","Date")],[M("canBorrow","boolean")]),
   C("c2","Book",[A("isbn","String"),A("title","String"),A("author","String"),A("publishedYear","int")],[M("availableCopies","int")]),
   C("c3","BookCopy",[A("barcode","String"),A("isAvailable","boolean")],[M("markBorrowed"),M("markReturned")]),
   C("c4","Loan",[A("id","UUID"),A("borrowDate","Date"),A("dueDate","Date"),A("returnDate","Date"),A("status","LoanStatus")],[M("isOverdue","boolean"),M("close")]),
   C("c5","Fine",[A("amount","decimal"),A("isPaid","boolean")],[M("pay")]),
   C("c6","Librarian",[A("id","UUID"),A("name","String"),A("staffCode","String")],[M("addCopy","BookCopy",params=[("book","Book"),("barcode","String")])]),
   E("c7","LoanStatus",["ACTIVE","RETURNED","OVERDUE"])],
  "relations":[
   R("composition","c2","c3","1","1..*","copies"),
   R("association","c1","c4","1","0..*","borrows"),
   R("association","c4","c3","0..*","1","copy"),
   R("composition","c4","c5","1","0..1","fine"),
   R("dependency","c6","c2",label="manages"),
   R("dependency","c4","c7")]}})

# ---------- 2 Cinema (medium, bullets)
samples.append({
 "id":"sample_002","domain":"cinema ticket booking","size":"medium","language":"en","style":"bullet list",
 "requirements":"Requirements for an online cinema ticket booking platform:\n- A cinema chain has several cinemas; each cinema has multiple auditoriums and each auditorium has a fixed layout of seats.\n- Admins manage movies (title, duration, rating, poster) and showtimes (movie, auditorium, start time, base price).\n- Any customer can browse showtimes by movie, cinema and date.\n- To book tickets, a customer selects one or more seats for a showtime and pays online through an external payment gateway. A booking always contains at least one ticket.\n- During payment the customer may enter a discount code; if it is valid the discount is applied to the total.\n- Registered members can view their booking history and cancel a booking up to two hours before the showtime; a cancelled booking triggers a refund.\n- Bookings have a status: pending, confirmed, cancelled. Payments have a status: initiated, succeeded, failed, refunded.",
 "usecase":{
  "system":{"name":"Cinema Ticket Booking System"},
  "actors":[act("a1","Customer"),act("a2","Registered Member"),act("a3","Admin"),act("a4","Payment Gateway","secondary")],
  "useCases":[
   uc("uc1","Browse Showtimes","View showtimes filtered by movie, cinema and date."),
   uc("uc2","Select Seats","Pick available seats for a showtime."),
   uc("uc3","Book Tickets","Create a booking containing one or more tickets."),
   uc("uc4","Make Payment","Pay the booking total via the payment gateway."),
   uc("uc5","Apply Discount Code","Apply a valid discount code to the total."),
   uc("uc6","Cancel Booking","Cancel a booking before the showtime and receive a refund."),
   uc("uc7","View Booking History","List past and upcoming bookings."),
   uc("uc8","Manage Movies","Create, update and remove movies."),
   uc("uc9","Manage Showtimes","Schedule showtimes in auditoriums.")],
  "relations":[ur("generalization","a2","a1"),
   ur("association","a1","uc1"),ur("association","a1","uc3"),
   ur("association","a2","uc6"),ur("association","a2","uc7"),
   ur("association","a3","uc8"),ur("association","a3","uc9"),
   ur("association","a4","uc4"),
   ur("include","uc3","uc2"),ur("include","uc3","uc4"),
   ur("extend","uc5","uc4","customer enters a valid discount code")]},
 "class":{
  "classes":[
   C("c1","Movie",[A("id","UUID"),A("title","String"),A("durationMinutes","int"),A("rating","String"),A("posterUrl","String")]),
   C("c2","Cinema",[A("id","UUID"),A("name","String"),A("address","String")]),
   C("c3","Auditorium",[A("id","UUID"),A("name","String"),A("capacity","int")]),
   C("c4","Seat",[A("id","UUID"),A("row","String"),A("number","int")]),
   C("c5","Showtime",[A("id","UUID"),A("startTime","DateTime"),A("basePrice","decimal")],[M("availableSeats","List<Seat>")]),
   C("c6","Customer",[A("id","UUID"),A("email","String"),A("isRegistered","boolean")]),
   C("c7","Booking",[A("id","UUID"),A("createdAt","DateTime"),A("totalAmount","decimal"),A("status","BookingStatus")],[M("calculateTotal","decimal"),M("cancel")]),
   C("c8","Ticket",[A("id","UUID"),A("price","decimal"),A("qrCode","String")]),
   C("c9","Payment",[A("id","UUID"),A("amount","decimal"),A("status","PaymentStatus"),A("gatewayRef","String")],[M("refund")]),
   C("c10","DiscountCode",[A("code","String"),A("percentage","int"),A("validUntil","Date")],[M("isValid","boolean")]),
   E("c11","BookingStatus",["PENDING","CONFIRMED","CANCELLED"]),
   E("c12","PaymentStatus",["INITIATED","SUCCEEDED","FAILED","REFUNDED"])],
  "relations":[
   R("composition","c2","c3","1","1..*","auditoriums"),
   R("composition","c3","c4","1","1..*","seats"),
   R("association","c5","c1","0..*","1","movie"),
   R("association","c5","c3","0..*","1","auditorium"),
   R("association","c7","c6","0..*","1","customer"),
   R("composition","c7","c8","1","1..*","tickets"),
   R("association","c8","c4","0..*","1","seat"),
   R("association","c8","c5","0..*","1","showtime"),
   R("association","c7","c9","1","1","payment"),
   R("association","c7","c10","0..*","0..1","discount"),
   R("dependency","c7","c11"),R("dependency","c9","c12")]}})

# ---------- 3 Food delivery (medium, user stories)
samples.append({
 "id":"sample_003","domain":"online food delivery","size":"medium","language":"en","style":"user stories",
 "requirements":"As a customer, I want to browse restaurants and their menus so that I can choose what to eat.\nAs a customer, I want to place an order with several menu items and pay online so that my food is prepared.\nAs a customer, I want to apply a promotion code while placing an order so that I get a discount.\nAs a customer, I want to track the status of my order (placed, accepted, preparing, delivering, delivered, cancelled) so that I know when it arrives.\nAs a customer, I want to rate an order after it is delivered so that I can share feedback.\nAs a restaurant owner, I want to manage my restaurant's menu (add, edit, disable items) so that customers see current offerings.\nAs a restaurant owner, I want to accept or reject incoming orders so that I control my kitchen load.\nAs a delivery driver, I want to update the delivery status of an order assigned to me so that the customer is informed.\nPayments are processed by an external payment gateway. Customers, restaurant owners and drivers are all users of the platform with a shared account model.",
 "usecase":{
  "system":{"name":"Food Delivery Platform"},
  "actors":[act("a1","Customer"),act("a2","Restaurant Owner"),act("a3","Delivery Driver"),act("a4","Payment Gateway","secondary")],
  "useCases":[
   uc("uc1","Browse Restaurants","View restaurants and their menus."),
   uc("uc2","Place Order","Create an order containing menu items from one restaurant."),
   uc("uc3","Pay for Order","Pay the order total online."),
   uc("uc4","Apply Promotion","Apply a promotion code to the order."),
   uc("uc5","Track Order","Follow the order status in real time."),
   uc("uc6","Rate Order","Leave a rating after delivery."),
   uc("uc7","Manage Menu","Add, edit or disable menu items."),
   uc("uc8","Accept Order","Accept or reject an incoming order."),
   uc("uc9","Update Delivery Status","Report pickup and delivery progress.")],
  "relations":[ur("association","a1","uc1"),ur("association","a1","uc2"),ur("association","a1","uc5"),ur("association","a1","uc6"),
   ur("association","a2","uc7"),ur("association","a2","uc8"),ur("association","a3","uc9"),ur("association","a4","uc3"),
   ur("include","uc2","uc3"),ur("extend","uc4","uc2","customer has a promotion code")]},
 "class":{
  "classes":[
   C("c1","User",[A("id","UUID"),A("name","String"),A("email","String"),A("phone","String"),A("passwordHash","String")],[M("login","boolean",params=[("password","String")])],abstract=True),
   C("c2","Customer",[A("defaultAddress","String")]),
   C("c3","RestaurantOwner",[A("businessLicense","String")]),
   C("c4","Driver",[A("vehiclePlate","String"),A("isAvailable","boolean")]),
   C("c5","Restaurant",[A("id","UUID"),A("name","String"),A("address","String"),A("isOpen","boolean")]),
   C("c6","MenuItem",[A("id","UUID"),A("name","String"),A("price","decimal"),A("isAvailable","boolean")]),
   C("c7","Order",[A("id","UUID"),A("createdAt","DateTime"),A("status","OrderStatus"),A("totalAmount","decimal")],[M("calculateTotal","decimal"),M("cancel")]),
   C("c8","OrderItem",[A("quantity","int"),A("unitPrice","decimal")],[M("subtotal","decimal")]),
   C("c9","Payment",[A("id","UUID"),A("amount","decimal"),A("isSuccessful","boolean"),A("gatewayRef","String")]),
   C("c10","Delivery",[A("id","UUID"),A("pickedUpAt","DateTime"),A("deliveredAt","DateTime")]),
   C("c11","Promotion",[A("code","String"),A("discountPercent","int"),A("expiresAt","Date")],[M("isValid","boolean")]),
   C("c12","Rating",[A("stars","int"),A("comment","String"),A("createdAt","DateTime")]),
   E("c13","OrderStatus",["PLACED","ACCEPTED","PREPARING","DELIVERING","DELIVERED","CANCELLED"])],
  "relations":[
   R("inheritance","c2","c1"),R("inheritance","c3","c1"),R("inheritance","c4","c1"),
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
   R("dependency","c7","c13")]}})

# ---------- 4 Parking lot (small, prose)
samples.append({
 "id":"sample_004","domain":"parking lot","size":"small","language":"en","style":"prose",
 "requirements":"A shopping mall wants software for its parking lot. The lot has a fixed number of parking spots, each of a given type: compact, large or motorbike. When a driver enters, the system finds a free spot matching the vehicle type (car or motorbike), assigns it and issues a parking ticket with the entry time and the vehicle's license plate. Drivers can check how many spots are available on a display board before entering. When the driver exits, the fee is calculated from the parking duration and the driver pays it; paying the fee is a mandatory part of exiting. A parking attendant can also view available spots and generates a daily revenue report at closing time.",
 "usecase":{
  "system":{"name":"Parking Lot System"},
  "actors":[act("a1","Driver"),act("a2","Parking Attendant")],
  "useCases":[
   uc("uc1","Enter Parking Lot","Get a spot assigned and receive a ticket."),
   uc("uc2","Exit Parking Lot","Return the ticket and leave."),
   uc("uc3","Pay Parking Fee","Pay the fee calculated from the parking duration."),
   uc("uc4","View Available Spots","See the number of free spots."),
   uc("uc5","Generate Daily Report","Produce the daily revenue report.")],
  "relations":[ur("association","a1","uc1"),ur("association","a1","uc2"),ur("association","a1","uc4"),
   ur("association","a2","uc4"),ur("association","a2","uc5"),ur("include","uc2","uc3")]},
 "class":{
  "classes":[
   C("c1","ParkingLot",[A("name","String"),A("hourlyRate","decimal")],[M("findFreeSpot","ParkingSpot",params=[("type","SpotType")]),M("availableCount","int"),M("dailyRevenue","decimal",params=[("date","Date")])]),
   C("c2","ParkingSpot",[A("number","String"),A("type","SpotType"),A("isOccupied","boolean")],[M("occupy"),M("release")]),
   C("c3","Vehicle",[A("licensePlate","String")],[M("requiredSpotType","SpotType")],abstract=True),
   C("c4","Car",[A("isCompact","boolean")]),
   C("c5","Motorbike",[]),
   C("c6","ParkingTicket",[A("id","UUID"),A("entryTime","DateTime"),A("exitTime","DateTime"),A("fee","decimal")],[M("calculateFee","decimal",params=[("hourlyRate","decimal")])]),
   E("c7","SpotType",["COMPACT","LARGE","MOTORBIKE"])],
  "relations":[
   R("composition","c1","c2","1","1..*","spots"),
   R("inheritance","c4","c3"),R("inheritance","c5","c3"),
   R("association","c6","c3","0..*","1","vehicle"),
   R("association","c6","c2","0..*","1","spot"),
   R("dependency","c2","c7")]}})

# ---------- 5 Hotel (medium, prose)
samples.append({
 "id":"sample_005","domain":"hotel reservation","size":"medium","language":"en","style":"prose",
 "requirements":"A boutique hotel needs a reservation and front-desk system. The hotel has rooms of different room types (single, double, suite), each type with a nightly rate that receptionists can update. Guests search available rooms for a date range and make a reservation; a reservation is for one room and has a status of pending, confirmed, cancelled or completed. Guests or receptionists can cancel a reservation. On arrival the receptionist checks the guest in, which opens a stay and an invoice. During the stay the guest can request room service, and each request is added as a line on the invoice. At check-out the receptionist closes the stay and the guest pays the invoice through the payment gateway; if the guest belongs to the loyalty program a discount is applied to the bill. Housekeeping staff update the room status (available, occupied, cleaning, maintenance) after cleaning.",
 "usecase":{
  "system":{"name":"Hotel Reservation System"},
  "actors":[act("a1","Guest"),act("a2","Receptionist"),act("a3","Housekeeping Staff"),act("a4","Payment Gateway","secondary")],
  "useCases":[
   uc("uc1","Search Rooms","Find available rooms for a date range."),
   uc("uc2","Make Reservation","Reserve a room for a date range."),
   uc("uc3","Cancel Reservation","Cancel an existing reservation."),
   uc("uc4","Check In","Open a stay and an invoice for a reservation."),
   uc("uc5","Check Out","Close the stay and settle the invoice."),
   uc("uc6","Pay Bill","Pay the invoice total."),
   uc("uc7","Apply Loyalty Discount","Reduce the bill for loyalty members."),
   uc("uc8","Request Room Service","Order a service added to the invoice."),
   uc("uc9","Update Room Status","Set the housekeeping status of a room."),
   uc("uc10","Manage Room Rates","Update nightly rates per room type.")],
  "relations":[ur("association","a1","uc1"),ur("association","a1","uc2"),ur("association","a1","uc3"),ur("association","a1","uc8"),
   ur("association","a2","uc2"),ur("association","a2","uc3"),ur("association","a2","uc4"),ur("association","a2","uc5"),ur("association","a2","uc10"),
   ur("association","a3","uc9"),ur("association","a4","uc6"),
   ur("include","uc2","uc1"),ur("include","uc5","uc6"),
   ur("extend","uc7","uc6","guest is a loyalty program member")]},
 "class":{
  "classes":[
   C("c1","Hotel",[A("name","String"),A("address","String")],[M("findAvailableRooms","List<Room>",params=[("from","Date"),("to","Date"),("type","RoomType")])]),
   C("c2","Room",[A("number","String"),A("floor","int"),A("status","RoomStatus")]),
   C("c3","RoomType",[A("name","String"),A("nightlyRate","decimal"),A("capacity","int")]),
   C("c4","Guest",[A("id","UUID"),A("fullName","String"),A("email","String"),A("isLoyaltyMember","boolean")]),
   C("c5","Reservation",[A("id","UUID"),A("checkInDate","Date"),A("checkOutDate","Date"),A("status","ReservationStatus")],[M("cancel"),M("nights","int")]),
   C("c6","Stay",[A("id","UUID"),A("actualCheckIn","DateTime"),A("actualCheckOut","DateTime")],[M("close")]),
   C("c7","Invoice",[A("id","UUID"),A("subtotal","decimal"),A("discount","decimal"),A("total","decimal")],[M("addLine",params=[("description","String"),("amount","decimal")]),M("applyLoyaltyDiscount")]),
   C("c8","InvoiceLine",[A("description","String"),A("amount","decimal"),A("createdAt","DateTime")]),
   C("c9","ServiceRequest",[A("id","UUID"),A("description","String"),A("price","decimal"),A("requestedAt","DateTime")]),
   C("c10","Payment",[A("id","UUID"),A("amount","decimal"),A("paidAt","DateTime"),A("gatewayRef","String")]),
   E("c11","RoomStatus",["AVAILABLE","OCCUPIED","CLEANING","MAINTENANCE"]),
   E("c12","ReservationStatus",["PENDING","CONFIRMED","CANCELLED","COMPLETED"])],
  "relations":[
   R("composition","c1","c2","1","1..*","rooms"),
   R("association","c2","c3","0..*","1","type"),
   R("association","c5","c4","0..*","1","guest"),
   R("association","c5","c2","0..*","1","room"),
   R("association","c6","c5","1","1","reservation"),
   R("composition","c6","c7","1","1","invoice"),
   R("composition","c7","c8","1","0..*","lines"),
   R("association","c9","c6","0..*","1","stay"),
   R("association","c7","c10","1","0..*","payments"),
   R("dependency","c2","c11"),R("dependency","c5","c12")]}})

# ---------- 6 Smart home (small, bullets)
samples.append({
 "id":"sample_006","domain":"smart home IoT","size":"small","language":"en","style":"bullet list",
 "requirements":"Smart home controller requirements:\n- The homeowner controls devices (smart lights and thermostats) from a mobile app: turn on/off, set brightness for lights, set target temperature for thermostats.\n- The homeowner can schedule a device action at a specific time; scheduling always relies on the basic device control.\n- The homeowner can create automation rules such as \"if outdoor temperature drops below 15°C, set the thermostat to 22°C\"; rules can target several devices, and weather conditions come from an external weather service.\n- Every device reports energy readings periodically; the homeowner views a monthly energy report.\n- Every device has a status: online, offline or error.\n- All devices expose the same control operations through a common interface.",
 "usecase":{
  "system":{"name":"Smart Home Controller"},
  "actors":[act("a1","Homeowner"),act("a2","Weather Service","secondary")],
  "useCases":[
   uc("uc1","Control Device","Turn a device on/off or change its setting."),
   uc("uc2","Schedule Device Action","Run a device action at a given time."),
   uc("uc3","Create Automation Rule","Define a condition-action rule across devices."),
   uc("uc4","View Energy Report","See monthly energy consumption per device.")],
  "relations":[ur("association","a1","uc1"),ur("association","a1","uc2"),ur("association","a1","uc3"),ur("association","a1","uc4"),
   ur("association","a2","uc3"),ur("include","uc2","uc1")]},
 "class":{
  "classes":[
   I("c1","Controllable",[M("turnOn"),M("turnOff"),M("isOn","boolean")]),
   C("c2","Device",[A("id","UUID"),A("name","String"),A("status","DeviceStatus"),A("isOn","boolean")],[M("turnOn"),M("turnOff"),M("isOn","boolean"),M("reportEnergy","EnergyReading")],abstract=True),
   C("c3","SmartLight",[A("brightness","int")],[M("setBrightness",params=[("level","int")])]),
   C("c4","Thermostat",[A("targetTemperature","float"),A("currentTemperature","float")],[M("setTarget",params=[("celsius","float")])]),
   C("c5","AutomationRule",[A("id","UUID"),A("name","String"),A("condition","String"),A("action","String"),A("isEnabled","boolean")],[M("evaluate","boolean"),M("execute")]),
   C("c6","EnergyReading",[A("timestamp","DateTime"),A("kilowattHours","float")]),
   E("c7","DeviceStatus",["ONLINE","OFFLINE","ERROR"])],
  "relations":[
   R("realization","c2","c1"),
   R("inheritance","c3","c2"),R("inheritance","c4","c2"),
   R("association","c5","c2","0..*","1..*","targets"),
   R("composition","c2","c6","1","0..*","readings"),
   R("dependency","c2","c7")]}})

# ---------- 7 E-learning (large, prose)
samples.append({
 "id":"sample_007","domain":"e-learning platform","size":"large","language":"en","style":"prose",
 "requirements":"We are building an online learning platform. Visitors register an account; every registered user is either a student, an instructor or an admin. Instructors create courses, organize them into modules, and upload lessons (video or text) into modules. A course also contains quizzes made of multiple-choice questions, and assignments with a due date. Students browse the course catalog and enroll in a course; enrolling in a paid course requires paying the course fee through a payment gateway, and a coupon code can be applied during payment. Enrolled students watch lessons, take quizzes (each attempt is scored automatically), and submit assignment files. Instructors grade submissions with a score and feedback. When a student passes the final quiz of a course the system issues a certificate for that enrollment. Students and instructors post messages in the course discussion forum. Admins manage user accounts (suspend, delete, change role). Enrollments have a status: active, completed or cancelled.",
 "usecase":{
  "system":{"name":"E-Learning Platform"},
  "actors":[act("a1","Registered User"),act("a2","Student"),act("a3","Instructor"),act("a4","Admin"),act("a5","Payment Gateway","secondary")],
  "useCases":[
   uc("uc1","Register Account","Create a new user account."),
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
   uc("uc12","Issue Certificate","Generate a certificate for a completed enrollment."),
   uc("uc13","Post in Forum","Write a message in the course forum."),
   uc("uc14","Manage Users","Suspend, delete or change the role of accounts.")],
  "relations":[ur("generalization","a2","a1"),ur("generalization","a3","a1"),
   ur("association","a1","uc1"),ur("association","a1","uc2"),ur("association","a1","uc13"),
   ur("association","a2","uc3"),ur("association","a2","uc6"),ur("association","a2","uc7"),ur("association","a2","uc8"),
   ur("association","a3","uc9"),ur("association","a3","uc10"),ur("association","a3","uc11"),
   ur("association","a4","uc14"),ur("association","a5","uc4"),
   ur("include","uc3","uc4"),ur("include","uc10","uc11"),
   ur("extend","uc5","uc4","student enters a coupon code"),
   ur("extend","uc12","uc7","student passes the final quiz of the course")]},
 "class":{
  "classes":[
   C("c1","User",[A("id","UUID"),A("email","String"),A("passwordHash","String"),A("fullName","String"),A("isSuspended","boolean")],[M("changePassword",params=[("newPassword","String")])],abstract=True),
   C("c2","Student",[]),
   C("c3","Instructor",[A("bio","String")]),
   C("c4","Admin",[],[M("suspendUser",params=[("user","User")])]),
   C("c5","Course",[A("id","UUID"),A("title","String"),A("description","String"),A("price","decimal"),A("isPublished","boolean")],[M("publish")]),
   C("c6","Module",[A("id","UUID"),A("title","String"),A("orderIndex","int")]),
   C("c7","Lesson",[A("id","UUID"),A("title","String"),A("contentType","String"),A("contentUrl","String"),A("durationMinutes","int")]),
   C("c8","Quiz",[A("id","UUID"),A("title","String"),A("passingScore","int"),A("isFinal","boolean")]),
   C("c9","Question",[A("text","String"),A("options","List<String>"),A("correctOptionIndex","int")]),
   C("c10","QuizAttempt",[A("id","UUID"),A("score","int"),A("submittedAt","DateTime")],[M("isPassed","boolean")]),
   C("c11","Assignment",[A("id","UUID"),A("title","String"),A("dueDate","Date"),A("maxScore","int")]),
   C("c12","Submission",[A("id","UUID"),A("fileUrl","String"),A("submittedAt","DateTime"),A("score","int"),A("feedback","String")],[M("grade",params=[("score","int"),("feedback","String")])]),
   C("c13","Enrollment",[A("id","UUID"),A("enrolledAt","DateTime"),A("status","EnrollmentStatus")],[M("complete")]),
   C("c14","Payment",[A("id","UUID"),A("amount","decimal"),A("paidAt","DateTime"),A("gatewayRef","String")]),
   C("c15","Coupon",[A("code","String"),A("discountPercent","int"),A("expiresAt","Date")],[M("isValid","boolean")]),
   C("c16","Certificate",[A("id","UUID"),A("issuedAt","Date"),A("verificationCode","String")]),
   C("c17","ForumPost",[A("id","UUID"),A("content","String"),A("postedAt","DateTime")]),
   E("c18","EnrollmentStatus",["ACTIVE","COMPLETED","CANCELLED"])],
  "relations":[
   R("inheritance","c2","c1"),R("inheritance","c3","c1"),R("inheritance","c4","c1"),
   R("association","c3","c5","1","0..*","teaches"),
   R("composition","c5","c6","1","1..*","modules"),
   R("composition","c6","c7","1","0..*","lessons"),
   R("composition","c5","c8","1","0..*","quizzes"),
   R("composition","c8","c9","1","1..*","questions"),
   R("association","c10","c8","0..*","1","quiz"),
   R("association","c10","c2","0..*","1","student"),
   R("composition","c5","c11","1","0..*","assignments"),
   R("association","c12","c11","0..*","1","assignment"),
   R("association","c12","c2","0..*","1","student"),
   R("association","c13","c2","0..*","1","student"),
   R("association","c13","c5","0..*","1","course"),
   R("association","c13","c14","1","0..1","payment"),
   R("association","c14","c15","0..*","0..1","coupon"),
   R("composition","c13","c16","1","0..1","certificate"),
   R("association","c17","c5","0..*","1","course"),
   R("association","c17","c1","0..*","1","author"),
   R("dependency","c13","c18")]}})

# ---------- 8 Hospital (medium, user stories)
samples.append({
 "id":"sample_008","domain":"hospital appointment","size":"medium","language":"en","style":"user stories",
 "requirements":"As a patient, I want to register with my personal details so that I can use the clinic's services.\nAs a patient, I want to book an appointment with a doctor in a department by choosing a free time slot so that I get a consultation.\nAs a patient, I want to reschedule or cancel my appointment so that I can adapt to my schedule.\nAs a receptionist, I want to book, reschedule and cancel appointments on behalf of patients who call the clinic.\nAs a receptionist, I want to manage each doctor's weekly schedule of time slots so that patients can only book real availability.\nAs the system, I want to send an SMS reminder 24 hours before each appointment through an external SMS gateway.\nAs a doctor, I want to view a patient's medical record and add a consultation note after the appointment so that the history is complete.\nAs a doctor, I want to add a prescription to a consultation when medication is needed, listing each medication with dosage and duration.\nAppointments have a status: scheduled, rescheduled, cancelled, completed. Booking or rescheduling always checks the doctor's availability first.",
 "usecase":{
  "system":{"name":"Hospital Appointment System"},
  "actors":[act("a1","Patient"),act("a2","Receptionist"),act("a3","Doctor"),act("a4","SMS Gateway","secondary")],
  "useCases":[
   uc("uc1","Register Patient","Create a patient profile."),
   uc("uc2","Book Appointment","Reserve a free time slot with a doctor."),
   uc("uc3","Reschedule Appointment","Move an appointment to another free slot."),
   uc("uc4","Cancel Appointment","Cancel a scheduled appointment."),
   uc("uc5","Check Doctor Availability","Look up free time slots of a doctor."),
   uc("uc6","Manage Doctor Schedule","Define a doctor's weekly time slots."),
   uc("uc7","Send Reminder","Send an SMS 24 hours before the appointment."),
   uc("uc8","View Medical Record","Read a patient's consultation history."),
   uc("uc9","Update Medical Record","Add a consultation note."),
   uc("uc10","Prescribe Medication","Attach a prescription to a consultation.")],
  "relations":[ur("association","a1","uc1"),ur("association","a1","uc2"),ur("association","a1","uc3"),ur("association","a1","uc4"),
   ur("association","a2","uc2"),ur("association","a2","uc3"),ur("association","a2","uc4"),ur("association","a2","uc6"),
   ur("association","a3","uc8"),ur("association","a3","uc9"),ur("association","a4","uc7"),
   ur("include","uc2","uc5"),ur("include","uc3","uc5"),
   ur("extend","uc10","uc9","treatment requires medication")]},
 "class":{
  "classes":[
   C("c1","Patient",[A("id","UUID"),A("fullName","String"),A("dateOfBirth","Date"),A("phone","String"),A("address","String")]),
   C("c2","Doctor",[A("id","UUID"),A("fullName","String"),A("specialty","String")],[M("freeSlots","List<TimeSlot>",params=[("date","Date")])]),
   C("c3","Department",[A("id","UUID"),A("name","String")]),
   C("c4","TimeSlot",[A("id","UUID"),A("startTime","DateTime"),A("endTime","DateTime"),A("isBooked","boolean")]),
   C("c5","Appointment",[A("id","UUID"),A("status","AppointmentStatus"),A("createdAt","DateTime")],[M("reschedule",params=[("newSlot","TimeSlot")]),M("cancel"),M("complete")]),
   C("c6","Reminder",[A("id","UUID"),A("sendAt","DateTime"),A("isSent","boolean")],[M("send")]),
   C("c7","MedicalRecord",[A("id","UUID"),A("bloodType","String"),A("allergies","String")]),
   C("c8","Consultation",[A("id","UUID"),A("date","Date"),A("diagnosis","String"),A("notes","String")]),
   C("c9","Prescription",[A("id","UUID"),A("issuedAt","Date")]),
   C("c10","PrescriptionItem",[A("dosage","String"),A("durationDays","int"),A("instructions","String")]),
   C("c11","Medication",[A("id","UUID"),A("name","String"),A("unit","String")]),
   E("c12","AppointmentStatus",["SCHEDULED","RESCHEDULED","CANCELLED","COMPLETED"])],
  "relations":[
   R("association","c2","c3","1..*","1","department"),
   R("composition","c2","c4","1","0..*","schedule"),
   R("association","c5","c1","0..*","1","patient"),
   R("association","c5","c2","0..*","1","doctor"),
   R("association","c5","c4","1","1","slot"),
   R("composition","c5","c6","1","0..*","reminders"),
   R("composition","c1","c7","1","1","record"),
   R("composition","c7","c8","1","0..*","consultations"),
   R("association","c8","c5","1","1","appointment"),
   R("composition","c8","c9","1","0..1","prescription"),
   R("composition","c9","c10","1","1..*","items"),
   R("association","c10","c11","0..*","1","medication"),
   R("dependency","c5","c12")]}})

# ---------- 9 Ride hailing (large, bullets)
samples.append({
 "id":"sample_009","domain":"ride hailing","size":"large","language":"en","style":"bullet list",
 "requirements":"Ride-hailing app requirements:\n- Users are riders, drivers or admins and share a common account (name, phone, email).\n- A driver registers with exactly one vehicle (plate, model, color) and uploads documents (license, insurance, registration). Each document has a status pending, approved or rejected; an admin verifies the documents.\n- A rider requests a ride by entering a pickup location and a drop-off location; the system estimates the fare using an external map service before the request is confirmed.\n- Nearby drivers receive the request; one driver accepts it, which creates a trip. The rider can track the driver's location on the map (provided by the map service) until pickup.\n- Either the rider or the driver can cancel the ride before pickup.\n- When the driver completes the trip the final fare (base + distance + time) is computed and the rider pays it through the payment gateway using a chosen payment method (cash, card, wallet). A promo code can be applied to the payment.\n- After the trip both rider and driver can rate each other (1-5 stars with a comment).\n- Riders and drivers can view their trip history.\n- Trip statuses: requested, accepted, in_progress, completed, cancelled.",
 "usecase":{
  "system":{"name":"Ride-Hailing System"},
  "actors":[act("a1","Rider"),act("a2","Driver"),act("a3","Admin"),act("a4","Map Service","secondary"),act("a5","Payment Gateway","secondary")],
  "useCases":[
   uc("uc1","Request Ride","Enter pickup and drop-off to request a ride."),
   uc("uc2","Estimate Fare","Compute an estimated fare from route data."),
   uc("uc3","Accept Ride","Accept a pending ride request."),
   uc("uc4","Track Driver Location","See the driver's live position."),
   uc("uc5","Cancel Ride","Cancel before pickup."),
   uc("uc6","Complete Ride","Finish the trip and compute the final fare."),
   uc("uc7","Pay Fare","Pay the final fare with a payment method."),
   uc("uc8","Apply Promo Code","Apply a discount to the payment."),
   uc("uc9","Rate Trip","Rate the other party after the trip."),
   uc("uc10","View Trip History","List past trips."),
   uc("uc11","Register as Driver","Sign up with a vehicle and upload documents."),
   uc("uc12","Verify Driver Documents","Approve or reject uploaded documents.")],
  "relations":[ur("association","a1","uc1"),ur("association","a1","uc4"),ur("association","a1","uc5"),ur("association","a1","uc9"),ur("association","a1","uc10"),
   ur("association","a2","uc3"),ur("association","a2","uc5"),ur("association","a2","uc6"),ur("association","a2","uc9"),ur("association","a2","uc10"),ur("association","a2","uc11"),
   ur("association","a3","uc12"),ur("association","a4","uc2"),ur("association","a4","uc4"),ur("association","a5","uc7"),
   ur("include","uc1","uc2"),ur("include","uc6","uc7"),
   ur("extend","uc8","uc7","rider enters a valid promo code")]},
 "class":{
  "classes":[
   C("c1","User",[A("id","UUID"),A("name","String"),A("phone","String"),A("email","String")],[],abstract=True),
   C("c2","Rider",[A("defaultPaymentMethod","PaymentMethod")]),
   C("c3","Driver",[A("licenseNumber","String"),A("isOnline","boolean"),A("currentLocation","Location")],[M("goOnline"),M("goOffline")]),
   C("c4","Admin",[],[M("verifyDocument",params=[("document","DriverDocument"),("approved","boolean")])]),
   C("c5","Vehicle",[A("plate","String"),A("model","String"),A("color","String")]),
   C("c6","DriverDocument",[A("id","UUID"),A("type","String"),A("fileUrl","String"),A("status","DocumentStatus")]),
   C("c7","Location",[A("latitude","double"),A("longitude","double"),A("address","String")]),
   C("c8","RideRequest",[A("id","UUID"),A("requestedAt","DateTime"),A("estimatedFare","decimal")],[M("cancel")]),
   C("c9","Trip",[A("id","UUID"),A("startedAt","DateTime"),A("completedAt","DateTime"),A("distanceKm","double"),A("status","TripStatus")],[M("start"),M("complete"),M("cancel")]),
   C("c10","Fare",[A("baseAmount","decimal"),A("distanceAmount","decimal"),A("timeAmount","decimal")],[M("total","decimal")]),
   C("c11","Payment",[A("id","UUID"),A("amount","decimal"),A("method","PaymentMethod"),A("paidAt","DateTime"),A("gatewayRef","String")]),
   C("c12","PromoCode",[A("code","String"),A("discountPercent","int"),A("expiresAt","Date")],[M("isValid","boolean")]),
   C("c13","Rating",[A("stars","int"),A("comment","String"),A("createdAt","DateTime")]),
   E("c14","TripStatus",["REQUESTED","ACCEPTED","IN_PROGRESS","COMPLETED","CANCELLED"]),
   E("c15","PaymentMethod",["CASH","CARD","WALLET"]),
   E("c16","DocumentStatus",["PENDING","APPROVED","REJECTED"])],
  "relations":[
   R("inheritance","c2","c1"),R("inheritance","c3","c1"),R("inheritance","c4","c1"),
   R("association","c3","c5","1","1","vehicle"),
   R("composition","c3","c6","1","1..*","documents"),
   R("association","c8","c2","0..*","1","rider"),
   R("association","c8","c7","0..*","1","pickup"),
   R("association","c8","c7","0..*","1","dropoff"),
   R("association","c9","c8","1","1","request"),
   R("association","c9","c3","0..*","1","driver"),
   R("composition","c9","c10","1","1","fare"),
   R("association","c10","c11","1","0..1","payment"),
   R("association","c11","c12","0..*","0..1","promo"),
   R("composition","c9","c13","1","0..2","ratings"),
   R("association","c13","c1","0..*","1","ratedBy"),
   R("dependency","c9","c14"),R("dependency","c11","c15"),R("dependency","c6","c16")]}})

# ---------- 10 Gym (small, prose)
samples.append({
 "id":"sample_010","domain":"gym membership","size":"small","language":"en","style":"prose",
 "requirements":"A fitness center wants to replace its paper records. People become members by purchasing a membership plan (monthly, quarterly or yearly) at the front desk or online; a membership has a start date, an end date and a status of active, expired or frozen. Members check in at the entrance by scanning their card; if the membership has expired, the front desk staff renews it before the member is allowed in. Trainers run group classes (yoga, spinning, boxing) with a fixed capacity and a schedule that trainers manage themselves. Members book a place in a class and can cancel the booking up to one hour before it starts.",
 "usecase":{
  "system":{"name":"Gym Membership System"},
  "actors":[act("a1","Member"),act("a2","Front Desk Staff"),act("a3","Trainer")],
  "useCases":[
   uc("uc1","Purchase Membership","Buy a membership plan."),
   uc("uc2","Check In","Enter the gym by scanning the member card."),
   uc("uc3","Renew Membership","Extend an expired membership."),
   uc("uc4","Book Class","Reserve a place in a group class."),
   uc("uc5","Manage Class Schedule","Create and update group classes.")],
  "relations":[ur("association","a1","uc1"),ur("association","a1","uc2"),ur("association","a1","uc4"),
   ur("association","a2","uc1"),ur("association","a2","uc3"),ur("association","a3","uc5"),
   ur("extend","uc3","uc2","membership has expired")]},
 "class":{
  "classes":[
   C("c1","Member",[A("id","UUID"),A("fullName","String"),A("cardNumber","String"),A("phone","String")],[M("hasActiveMembership","boolean")]),
   C("c2","MembershipPlan",[A("name","String"),A("durationMonths","int"),A("price","decimal")]),
   C("c3","Membership",[A("id","UUID"),A("startDate","Date"),A("endDate","Date"),A("status","MembershipStatus")],[M("renew",params=[("plan","MembershipPlan")]),M("isExpired","boolean")]),
   C("c4","Trainer",[A("id","UUID"),A("fullName","String"),A("specialty","String")]),
   C("c5","GymClass",[A("id","UUID"),A("name","String"),A("startTime","DateTime"),A("capacity","int")],[M("hasFreePlace","boolean")]),
   C("c6","ClassBooking",[A("id","UUID"),A("bookedAt","DateTime"),A("isCancelled","boolean")],[M("cancel")]),
   E("c7","MembershipStatus",["ACTIVE","EXPIRED","FROZEN"])],
  "relations":[
   R("association","c3","c1","0..*","1","member"),
   R("association","c3","c2","0..*","1","plan"),
   R("association","c5","c4","0..*","1","trainer"),
   R("association","c6","c1","0..*","1","member"),
   R("association","c6","c5","0..*","1","class"),
   R("dependency","c3","c7")]}})

# ---------- lint
MULT=re.compile(r"^(\d+|\*)(\.\.(\d+|\*))?$")
def lint(s):
    errs=[]
    u=s["usecase"]; ids={}
    for a in u["actors"]: ids[a["id"]]="actor"
    for x in u["useCases"]:
        if x["id"] in ids: errs.append("dup id "+x["id"])
        ids[x["id"]]="uc"
    for r in u["relations"]:
        f,t=ids.get(r["from"]),ids.get(r["to"])
        if not f or not t: errs.append(f"uc rel missing {r}")
        elif r["type"]=="association" and {f,t}!={"actor","uc"}: errs.append(f"assoc must be actor-uc {r}")
        elif r["type"] in ("include","extend") and (f,t)!=("uc","uc"): errs.append(f"{r['type']} must be uc-uc {r}")
        elif r["type"]=="generalization" and f!=t: errs.append(f"generalization must be same kind {r}")
    linked={r["to"] if ids.get(r["to"])=="uc" else r["from"] for r in u["relations"] if r["type"]=="association"}
    for r in u["relations"]:
        if r["type"] in ("include","extend"):
            if r["from"] in linked: linked.add(r["to"])
            if r["to"] in linked: linked.add(r["from"])
    for x in u["useCases"]:
        if x["id"] not in linked: errs.append("uc without actor "+x["name"])
    c=s["class"]; cids={}; names=set()
    for k in c["classes"]:
        if k["id"] in cids: errs.append("dup class id "+k["id"])
        if k["name"] in names: errs.append("dup class name "+k["name"])
        cids[k["id"]]=k; names.add(k["name"])
    for r in c["relations"]:
        if r["from"] not in cids or r["to"] not in cids: errs.append(f"class rel missing {r}")
        if r["from"]==r["to"]: errs.append(f"self rel {r}")
        for m in ("fromMultiplicity","toMultiplicity"):
            if m in r and not MULT.match(r[m]): errs.append(f"bad mult {r}")
        if r["type"]=="realization" and cids.get(r["to"],{}).get("kind")!="interface": errs.append(f"realization target not interface {r}")
    parents={}
    for r in c["relations"]:
        if r["type"]=="inheritance": parents.setdefault(r["from"],[]).append(r["to"])
    def cyc(n,seen):
        if n in seen: return True
        return any(cyc(p,seen|{n}) for p in parents.get(n,[]))
    for n in parents:
        if cyc(n,set()): errs.append("inheritance cycle at "+n)
    return errs

os.makedirs("out",exist_ok=True)
with open("out/samples.jsonl","w") as jl:
    for s in samples:
        e=lint(s)
        nu,nc=len(s["usecase"]["useCases"]),len(s["class"]["classes"])
        print(s["id"],s["size"],f"UC={nu} classes={nc}", "OK" if not e else e)
        json.dump(s,open(f"out/{s['id']}.json","w"),indent=2,ensure_ascii=False)
        jl.write(json.dumps(s,ensure_ascii=False)+"\n")

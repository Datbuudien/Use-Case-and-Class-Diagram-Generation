# Checklist chấm sơ đồ (chỉ người điều phối xem)

Không đưa file này cho người tham gia. Chấm **sau buổi**, trên file đã xuất bằng **Xuất → Cả dự án (.json)** của từng project (`P01-T1.json`…), không tính vào thời gian.

## Quy tắc chấm

- Mỗi dòng 1 điểm, không có nửa điểm. `checklist_score` trong `data/timing.csv` = số dòng đạt.
- Tên khác vẫn đạt nếu cùng nghĩa (`Resident` thay `Member`, `Allocation` thay `PlotApplication`). Tên tiếng Việt cũng đạt.
- **Actor**: có actor đúng vai, nối với ít nhất một use case của vai đó. Actor phụ (`secondary`) phải là hệ thống bên ngoài.
- **Use case**: có use case cùng nghĩa, nối với đúng actor. Gộp hai use case thành một (vd. "Manage Plots" thay "Add Plot" + "Lock Plot") vẫn đạt dòng đó.
- **Include / extend**: đúng loại và đúng chiều (include: base → included; extend: extending → base, có điều kiện).
- **Lớp**: có lớp cùng nghĩa, thiếu nhiều nhất **một** thuộc tính trong danh sách; kiểu dữ liệu hợp lý (không xét `int` hay `long`, `double` hay `decimal`). Enum: có đủ các giá trị (tên giá trị tuỳ ý).
- **Quan hệ**: đúng cặp lớp, loại hợp lý (association / aggregation / composition đều đạt trừ khi dòng ghi rõ), bội số hai đầu đúng như dòng ghi hoặc như cột "Chấp nhận".
- Phần thừa (lớp, use case không có trong đề) không bị trừ điểm; ghi vào cột `notes` nếu đáng kể.
- Khi sửa checklist phải sửa `CHECKLIST_MAX` trong `score_study.py` (test `test_checklist_max_matches_the_facilitator_checklists` sẽ báo).

Nên có người chấm thứ hai cho khoảng 20 % số sơ đồ (chọn ngẫu nhiên, không biết điều kiện) và ghi tỉ lệ đồng ý.

## T1 — Vườn rau cộng đồng (20 dòng)

| ID | Phần tử | Chấp nhận |
|---|---|---|
| T1-U1 | Actor `Member` (primary) | `Resident`, `Gardener` |
| T1-U2 | Actor `Garden Manager` (primary) | `Manager`, `Administrator` |
| T1-U3 | UC `Register Membership` — Member | |
| T1-U4 | UC `Submit Plot Application` — Member | |
| T1-U5 | UC `Record Care Log` — Member | tách riêng `Record Harvest` cũng đạt |
| T1-U6 | UC `Manage Plots` (thêm, tạm khoá) — Garden Manager | `Add Plot` + `Lock Plot` |
| T1-U7 | UC `Create Season` — Garden Manager | |
| T1-U8 | UC `Review Plot Application` (duyệt / từ chối) — Garden Manager | `Approve` + `Reject` |
| T1-U9 | UC `Check Plot Availability`, `Review Plot Application` **include** nó | |
| T1-C1 | `Member`: fullName, phoneNumber, apartmentNumber | |
| T1-C2 | `Plot`: code, areaSqm, hasOwnTap: boolean, isLocked: boolean | |
| T1-C3 | `Season`: name, startDate, endDate | |
| T1-C4 | `PlotApplication`: submittedAt, status: ApplicationStatus | |
| T1-C5 | `CareLogEntry`: date, activity: CareActivity, note, harvestKg (có thể rỗng) | |
| T1-C6 | enum `ApplicationStatus` {PENDING, APPROVED, REJECTED} | |
| T1-C7 | enum `CareActivity` {SOWING, WATERING, FERTILIZING, HARVESTING} | |
| T1-R1 | `Member` 1 — 0..* `PlotApplication` | |
| T1-R2 | `PlotApplication` 0..* — 1 `Plot` | |
| T1-R3 | `PlotApplication` 0..* — 1 `Season` | |
| T1-R4 | `CareLogEntry` 0..* — 1 `PlotApplication` | `CareLogEntry` gắn `Plot` **và** `Member` |

## T2 — Trạm cứu hộ và nhận nuôi thú cưng (36 dòng)

| ID | Phần tử | Chấp nhận |
|---|---|---|
| T2-U1 | Actor `Adopter` (primary) | |
| T2-U2 | Actor `Staff Member` (primary) | `Shelter Staff` |
| T2-U3 | Actor `Veterinarian` (primary) | |
| T2-U4 | Actor `Payment Gateway` (secondary) | |
| T2-U5 | UC `Browse Available Animals` — Adopter | |
| T2-U6 | UC `Submit Adoption Application` — Adopter | |
| T2-U7 | UC `Register Animal Intake` — Staff Member | |
| T2-U8 | UC `Assign Kennel`, `Register Animal Intake` **include** nó | |
| T2-U9 | UC `Perform Health Check` — Veterinarian | |
| T2-U10 | UC `Implant Microchip` **extend** `Perform Health Check`, có điều kiện (thú chưa có chip) | |
| T2-U11 | UC thăm nhà (hẹn lịch + ghi kết quả) — Staff Member | một hoặc hai use case |
| T2-U12 | UC `Review Adoption Application` (duyệt / từ chối) — Staff Member | |
| T2-U13 | UC `Sign Adoption Contract` — Staff Member | |
| T2-U14 | UC `Pay Adoption Fee`, `Sign Adoption Contract` **include** nó, nối `Payment Gateway` | |
| T2-C1 | `Account` **abstract**: fullName, email, phoneNumber | `User`, `Person` |
| T2-C2 | `Adopter`: address, hasYard: boolean | |
| T2-C3 | `StaffMember`: employeeCode | |
| T2-C4 | `Veterinarian`: licenseNumber | |
| T2-C5 | `Animal`: name, species, estimatedBirthYear, intakeDate, status: AnimalStatus | |
| T2-C6 | `Kennel`: code, capacity | |
| T2-C7 | `HealthCheck`: checkDate, weightKg, notes, isFitForAdoption: boolean | |
| T2-C8 | `Microchip`: chipNumber, implantedOn | thuộc tính `chipNumber`, `chipImplantedOn` (có thể rỗng) trên `Animal` |
| T2-C9 | `AdoptionApplication`: submittedAt, status: ApplicationStatus | |
| T2-C10 | `HomeVisit`: scheduledAt, notes, passed: boolean | |
| T2-C11 | `AdoptionContract`: signedOn, fee | |
| T2-C12 | enum `AnimalStatus` {IN_CARE, AVAILABLE, RESERVED, ADOPTED} | |
| T2-C13 | enum `ApplicationStatus` {SUBMITTED, HOME_VISIT_SCHEDULED, APPROVED, REJECTED} | |
| T2-R1 | `Adopter`, `StaffMember`, `Veterinarian` **generalization** → `Account` (đủ cả 3) | |
| T2-R2 | `Kennel` 1 — 0..* `Animal` | `Kennel` 0..1 |
| T2-R3 | `Animal` 1 — 0..* `HealthCheck` | composition |
| T2-R4 | `Veterinarian` 1 — 0..* `HealthCheck` | |
| T2-R5 | `Animal` 1 — 0..1 `Microchip` | đạt luôn nếu chip là thuộc tính của `Animal` |
| T2-R6 | `Adopter` 1 — 0..* `AdoptionApplication` | |
| T2-R7 | `AdoptionApplication` 0..* — 1 `Animal` | |
| T2-R8 | `AdoptionApplication` 1 — 0..1 `HomeVisit` | |
| T2-R9 | `AdoptionApplication` 1 — 0..1 `AdoptionContract` | |

## T3 — Ngân hàng thực phẩm từ thiện (59 dòng)

| ID | Phần tử | Chấp nhận |
|---|---|---|
| T3-U1 | Actor `Donor` (primary) | |
| T3-U2 | Actor `Warehouse Coordinator` (primary) | `Coordinator` |
| T3-U3 | Actor `Agency Representative` (primary) | `Partner Agency` |
| T3-U4 | Actor `Volunteer` (primary) | |
| T3-U5 | Actor `SMS Service` (secondary) | `SMS Gateway` |
| T3-U6 | UC `Pledge Donation` — Donor | |
| T3-U7 | UC `View Donation History` — Donor | |
| T3-U8 | UC `Receive Donation` — Warehouse Coordinator | |
| T3-U9 | UC `Check Expiry Dates`, `Receive Donation` **include** nó | |
| T3-U10 | UC `Issue Donation Receipt` **extend** `Receive Donation`, có điều kiện (nhà hảo tâm là doanh nghiệp) | |
| T3-U11 | UC `Manage Food Items` — Warehouse Coordinator | |
| T3-U12 | UC `Manage Storage Zones` — Warehouse Coordinator | gộp với U11 thành một UC thì U11 và U12 cùng đạt |
| T3-U13 | UC `Submit Distribution Request` — Agency Representative | |
| T3-U14 | UC `Cancel Distribution Request` — Agency Representative | |
| T3-U15 | UC `Verify Partner Agency` — Warehouse Coordinator | |
| T3-U16 | UC `Approve Distribution Request` — Warehouse Coordinator | |
| T3-U17 | UC `Allocate Stock Lots`, `Approve Distribution Request` **include** nó | |
| T3-U18 | UC `Create Shipment` — Warehouse Coordinator | |
| T3-U19 | UC `Confirm Delivery` — Agency Representative | |
| T3-U20 | UC `Manage Volunteer Shifts` — Warehouse Coordinator | |
| T3-U21 | UC `Record Shift Attendance` — Warehouse Coordinator | |
| T3-U22 | UC `Sign Up for Shift` — Volunteer | |
| T3-U23 | UC `Cancel Shift Signup` — Volunteer | |
| T3-U24 | UC `Send Shift Reminder`, nối `SMS Service` | |
| T3-C1 | `UserAccount` **abstract**: fullName, email, phoneNumber, createdAt | `User`, `Account` |
| T3-C2 | `Donor`: isBusiness: boolean, taxCode (có thể rỗng) | enum loại nhà hảo tâm thay `isBusiness` |
| T3-C3 | `Volunteer`: emergencyPhone | |
| T3-C4 | `AgencyRepresentative`: position | |
| T3-C5 | `PartnerAgency`: name, address, licenseNumber, isVerified: boolean | |
| T3-C6 | `FoodItem`: name, unit, storageType: StorageType | |
| T3-C7 | `StorageZone`: code, storageType: StorageType, capacityKg | |
| T3-C8 | `Donation`: pledgedAt, status: DonationStatus | |
| T3-C9 | `DonationLine`: quantity, expiryDate | |
| T3-C10 | `StockLot`: lotCode, remainingQuantity, expiryDate | |
| T3-C11 | `DonationReceipt`: receiptNumber, issuedOn | thuộc tính `receiptNumber`, `receiptIssuedOn` (có thể rỗng) trên `Donation` |
| T3-C12 | `DistributionRequest`: submittedAt, neededBy, status: RequestStatus | |
| T3-C13 | `RequestLine`: quantity | |
| T3-C14 | `Shipment`: dispatchedAt, vehiclePlate, receivedAt (có thể rỗng) | |
| T3-C15 | `VolunteerShift`: shiftDate, startTime, endTime, task, maxVolunteers | |
| T3-C16 | `ShiftSignup`: signedUpAt, attended: boolean | |
| T3-C17 | enum `StorageType` {DRY, CHILLED, FROZEN} | |
| T3-C18 | enum `DonationStatus` {PLEDGED, RECEIVED, REJECTED} | |
| T3-C19 | enum `RequestStatus` {SUBMITTED, APPROVED, DELIVERED, CANCELLED} | |
| T3-C20 | `Donor`, `Volunteer`, `AgencyRepresentative` **generalization** → `UserAccount` (đủ cả 3) | thêm `WarehouseCoordinator` cũng đạt |
| T3-R1 | `Donor` 1 — 0..* `Donation` | |
| T3-R2 | `Donation` 1 — 1..* `DonationLine` | composition; `0..*` phía line |
| T3-R3 | `DonationLine` 0..* — 1 `FoodItem` | |
| T3-R4 | `StockLot` 0..* — 1 `FoodItem` | |
| T3-R5 | `StorageZone` 1 — 0..* `StockLot` | |
| T3-R6 | `DonationLine` 1 — 0..1 `StockLot` | |
| T3-R7 | `Donation` 1 — 0..1 `DonationReceipt` | đạt luôn nếu biên nhận là thuộc tính của `Donation` |
| T3-R8 | `PartnerAgency` 1 — 1..* `AgencyRepresentative` | `0..*` phía đại diện |
| T3-R9 | `PartnerAgency` 1 — 0..* `DistributionRequest` | nối qua `AgencyRepresentative` |
| T3-R10 | `DistributionRequest` 1 — 1..* `RequestLine` | composition; `0..*` phía line |
| T3-R11 | `RequestLine` 0..* — 1 `FoodItem` | |
| T3-R12 | `RequestLine` 0..* — 0..1 `StockLot` (lô được phân bổ) | |
| T3-R13 | `DistributionRequest` 1 — 0..1 `Shipment` | |
| T3-R14 | `VolunteerShift` 1 — 0..* `ShiftSignup` | |
| T3-R15 | `Volunteer` 1 — 0..* `ShiftSignup` | |

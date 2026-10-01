# Lịch sử audit và biên bản đóng băng UML samples

> **Cập nhật 2026-09-30 — `samples-v1.7`:** so với v1.6 chỉ mẫu few-shot 007 thay đổi; 8 mẫu `test_seed`
> giữ nguyên từng byte. Requirements được bổ sung để mọi thuộc tính ngoài nhóm định danh đều có căn cứ (theo policy
> mới), và constraint enrollment/catalog trộn target đã được tách (chi tiết ở README, Round 8).
> Fingerprint mới: `6cc01df2975c5cd56109ba055f635a08a65c43192ad78c81435406032e6dbae1`.

> **Trạng thái hiện tại — 2026-09-16:** bộ 11 mẫu English, schema `1.2`, dataset
> `samples-v1.5` đã được chấp nhận làm **frozen golden seed**. Toàn bộ finding
> Major/Minor được ghi trong audit ngày 2026-09-15 bên dưới đã được xử lý hoặc
> khép lại bằng policy rõ ràng; chúng được giữ nguyên làm lịch sử, không phải lỗi
> còn mở. Bài toán input tiếng Việt vẫn nằm ngoài phạm vi bộ seed này.
>
> Fingerprint SHA-256 chuẩn hóa:
> `7e0279f7753642a638155b8e901febf3b7c5a237d6a85e5c09c14e82627445cc`.

## 1. Kết luận nhanh

Bộ dữ liệu đã qua bốn lớp kiểm tra: schema/lint và canonical drift, pytest,
PlantUML render/artifact drift, rồi normalized freeze hash. Việc duyệt trực quan
22 sơ đồ cũng đã được chủ dự án xác nhận hoàn tất. Vì vậy `samples-v1.5` hiện đủ
điều kiện làm golden seed, mock data cho editor, few-shot seed và test seed theo
đúng phân chia trong `split_manifest.json`.

Từ thời điểm này, sửa nội dung nghiệp vụ, canonical JSON hoặc split phải bump
`datasetVersion`, duyệt lại và tạo freeze manifest mới. Không được đưa test seed
vào train/few-shot. Thay đổi tooling/tài liệu/format chỉ được giữ nguyên version
khi `freeze_dataset.py --check` vẫn xanh.

### Mức độ

- **Critical:** JSON/UML không dùng được hoặc mâu thuẫn trực tiếp làm sai toàn bộ
  sample. Hiện không còn finding mức này.
- **Major:** có thể làm teacher/model học sai, làm gold label không suy ra từ input,
  hoặc khiến CI báo xanh giả. Phải xử lý trước khi khóa few-shot/test chính thức.
- **Minor:** điểm chưa khép kín hoặc policy/tooling chưa chặt; không chặn mock/editor
  smoke test nhưng nên xử lý trước baseline chính thức.

## 2. Trạng thái đóng băng có thể tái hiện

Chạy từ repository root:

```powershell
py -B ml/schema/generate.py --check
py -B -m pytest ml/schema/tests -q -p no:cacheprovider
py -B ml/schema/visualize_samples.py --plantuml-jar <path-to-plantuml-1.2026.8.jar> --check
py -B ml/schema/freeze_dataset.py --check
git diff --check
```

Kết quả tại thời điểm đóng băng:

| Kiểm tra | Kết quả | Ý nghĩa |
|---|---|---|
| Generator/lint/canonical drift | **PASS** | 11 JSON và JSONL khớp source of truth; không có file sample lạ. |
| Pydantic + semantic/mutation/regression tests | **PASS, 74/74** | Thu thập và chạy được bằng pytest; negative cases assert đúng code/path. |
| Split manifest | **PASS** | 3 few-shot + 8 test seed + 0 train; disjoint, exhaustive và version-matched. |
| PlantUML/gallery drift | **PASS** | 22/22 sơ đồ render hợp lệ; đủ 45 artifact kể cả gallery index. |
| Freeze verification | **PASS** | Sample, JSONL, split và aggregate fingerprint khớp `freeze_manifest.json`. |
| Source/patch whitespace | **PASS** | `git diff --check` exit code `0`; source hygiene test xanh. |

`generate_and_lint.py` và `test_lint.py` hiện là compatibility wrappers an toàn
cho lệnh cũ; chúng không còn chứa generator schema v1.1 hay runner gây lỗi lúc
pytest collect.

Split hiện tại:

- `few_shot`: `sample_001`, `sample_003`, `sample_007`;
- `test_seed`: `sample_002`, `sample_004`, `sample_005`, `sample_006`,
  `sample_008`, `sample_009`, `sample_010`, `sample_011`;
- `train`: rỗng.

## 3. Findings lịch sử của 10 sample trước vòng sửa

> Các mục 3–8 dưới đây là bằng chứng audit tại schema v1.1. Tất cả đã được xử lý
> qua các round ghi trong `README.md`; không dùng chúng như danh sách lỗi hiện tại.

### 3.1 `sample_001` — Library

#### Major — `Fine.amount` vi phạm derived-data policy

- `c5 Fine.amount` là plain attribute.
- `class.k7`, category `derivation`, định nghĩa trực tiếp
  `amount = DAILY_RATE * overdueDays`.
- README nói plain attribute không được là giá trị có thể dẫn xuất.

**Cần làm:** thêm `isDerived: true` cho `amount`, hoặc thay nó bằng method nếu không
lưu snapshot.

#### Major — gold label `DAILY_RATE = "0.50"` không suy ra từ requirements

Requirements chỉ nói “a fixed daily rate”; không nêu giá trị `0.50` hoặc đơn vị
tiền tệ. Việc bắt model sinh đúng hằng số này sẽ chấm một chi tiết không có trong
input.

**Cần làm:** ghi rõ giá trị và currency trong requirements, hoặc mô hình rate như
cấu hình thay vì hard-coded golden constant.

#### Major — lifecycle của Fine chưa khép kín

- `e4` cho phép một Loan có `0..1` Fine.
- `class.k2` yêu cầu associated Fine đã được trả khi return overdue.
- Không có rule tạo đúng một Fine khi Loan được trả sau hạn.
- `c5.pay()` không có postcondition cập nhật `isPaid` và `paidAt`.

**Cần làm:** thêm creation rule, postcondition
`pay() -> isPaid = true, paidAt = now`, và invariant
`isPaid iff paidAt != null`.

#### Minor — overdue state và `overdueDays()` chưa định nghĩa đủ hai chiều

`class.k1` nói overdue theo thời gian kéo status sang `OVERDUE`, nhưng chưa khóa
chiều ngược lại và chưa có công thức cho `overdueDays()`.

**Cần làm:** định nghĩa đầy đủ state transition và công thức, ví dụ dựa trên
`returnDate ?? today`.

#### Minor — `Book.availableCopies()` chưa có nguồn từ requirements

Requirements yêu cầu kiểm tra chosen copy có available hay không; không yêu cầu
hiển thị số lượng copy khả dụng. Method này trái policy “chỉ thêm behavior được
requirements nêu”.

**Cần làm:** bổ sung requirement tương ứng hoặc bỏ method khỏi gold diagram.

### 3.2 `sample_002` — Cinema booking

#### Major — công thức discount sai đơn vị

`class.k4` ghi `sum of ticket prices minus the discount percentage`. Không thể trừ
trực tiếp một percentage khỏi một số tiền.

**Cần làm:** dùng công thức rõ ràng, ví dụ
`totalAmount = subtotal * (1 - percentage / 100)`, và nêu trường hợp không có
discount.

#### Major — thiếu liên kết số tiền thanh toán

`e10` nối `c8 Booking` với `c10 Payment`, nhưng không có invariant/postcondition
rằng một attempt `SUCCEEDED` phải có `Payment.amount = Booking.totalAmount`.

**Cần làm:** thêm rule khóa amount tại thời điểm tạo payment attempt.

#### Major — booking PENDING có thể giữ ghế vô hạn

- `usecase.k2` và `class.k1` coi ticket trong cả `PENDING` và `CONFIRMED` là giữ ghế.
- Payment có thể `FAILED`.
- Không có hold deadline, trạng thái `EXPIRED`, auto-cancel hoặc release rule.

Một booking bị bỏ dở có thể khóa ghế mãi.

**Cần làm:** chốt một policy: hold timeout/`EXPIRED`, auto-cancel sau failed
payment, hoặc chỉ reserve atomically khi confirmation thành công.

### 3.3 `sample_003` — Food delivery

#### Major — cancel/reject sau payment không có refund/capture policy

- `r11`: `Place Order include Pay for Order`.
- Customer có thể `cancel()` khi `PLACED`.
- Restaurant owner có thể `reject()` khi `PLACED`.
- `c9 Payment` chỉ có `isSuccessful`; không có refund state, refund method hoặc
  authorization/capture flow.

**Cần làm:** thêm refund cho cancel/reject, hoặc đổi nghiệp vụ thành authorize trước
accept và capture sau accept; requirements phải nói rõ lựa chọn này.

#### Major — promotion precondition bị gắn sai category và thiếu timing

`class.k4` có category `postcondition` nhưng chứa câu
`applyPromotion() requires promotion.isValid()`.

**Cần làm:** tách thành `precondition`, đồng thời chỉ cho apply trước khi
`totalAmount` và payment amount được snapshot.

#### Major — thiếu invariant giữa Payment và Order total

`e10` nối `c7 Order` với `c9 Payment`, nhưng không có rule
`Payment.amount = Order.totalAmount`.

**Cần làm:** thêm invariant/postcondition tại thời điểm payment được tạo.

#### Minor — công thức promotion chưa nói rõ percentage

`class.k2` ghi “minus promotion discount”, trong khi `c11` lưu
`discountPercent`.

**Cần làm:** viết công thức phần trăm đầy đủ để gold constraint không mơ hồ.

### 3.4 `sample_004` — Parking lot

#### Major — policy không biểu diễn được lifecycle-derived nullable value

- `c6 ParkingTicket.fee` null trước `beginExit()`.
- `class.k4/k5` tính và lưu fee khi bắt đầu exit.
- Field hiện là plain nullable attribute, trái policy “plain attributes must not
  be derivable”.
- Nếu thêm đồng thời `isDerived: true`, linter hiện lại cấm derived + nullable.

**Cần làm:** chọn một trong các cách:

1. Cho phép calculated field nullable trước khi được tính và định nghĩa lifecycle;
2. tạo `ParkingCharge` non-null tại `beginExit()`; hoặc
3. chỉ giữ `calculateFee()` và không persist `fee`.

#### Minor — compact-car fallback chưa có trong class behavior

Fallback COMPACT sang LARGE đã có trong requirements và `usecase.k2`, nhưng chưa
có constraint cho `c1.findFreeSpot(type)`.

**Cần làm:** nếu class diagram phải tự đủ nghĩa, thêm selection rule cho method.

#### Minor — DailyRevenueReport chưa có công thức chính xác

`class.k8` chỉ nói computed over closed tickets, chưa nói rõ
`ticketCount = count(...)` và
`totalRevenue = sum(ParkingPayment.amount)` của report date.

#### Minor — trạng thái ticket lúc issue chưa được khóa

`c1.issueTicket()` chưa có postcondition đặt `isClosed = false`, `exitTime = null`
và `fee = null`.

### 3.5 `sample_005` — Hotel

#### Minor — thiếu postcondition khởi tạo Reservation

Requirements nói reservation “is pending when created”, nhưng constraints của
`c5 Reservation` chỉ mô tả confirm/cancel/Stay.

**Cần làm:** thêm postcondition
`A newly created Reservation has status PENDING.`

### 3.6 `sample_006` — Smart home

#### Major — nullable command value không khớp method signature

- `c7 RuleAction.value` và `c8 ScheduledCommand.value` có `isNullable: true`.
- `class.k5` yêu cầu value null cho `TURN_ON`/`TURN_OFF`.
- `class.k2/k4` truyền `value` vào `target.execute(command, value)`.
- `c2 Device.execute(command: DeviceCommand, value: float)` lại biểu diễn value
  bắt buộc.

**Cần làm:** bổ sung nullable parameter vào schema, dùng command request object,
hoặc overload `execute(command)` và `execute(command, value)`.

#### Major — `RuleCondition.usesWeather` là derived nhưng chưa đánh dấu

`c6.usesWeather` là boolean thường, trong khi `class.k6`, category `derivation`,
định nghĩa nó từ `metric`.

**Cần làm:** thêm `isDerived: true` hoặc thay bằng method
`usesWeather(): boolean`.

### 3.7 `sample_007` — E-learning

#### Major — `changeRole()` xung đột với invariant dùng current role

- `c1 User.changeRole(role)` cho phép đổi role.
- `class.k3` yêu cầu `Course.instructor.role == INSTRUCTOR` như invariant.
- `class.k4` yêu cầu `Enrollment.student.role == STUDENT` như invariant.

Khi một Instructor đang sở hữu Course hoặc Student có Enrollment đổi role, dữ
liệu lịch sử lập tức vi phạm invariant.

**Cần làm:** kiểm tra role tại thời điểm tạo association, bắt buộc reassign trước
khi đổi role, hoặc dùng `RoleAssignment(validFrom, validTo)`. `class.k14` cũng nên
ghi rõ role được kiểm tra tại thời điểm tạo ForumPost.

#### Minor — multiple-choice indexes chưa có bounds

`c6 Question.correctOptionIndex` và `c8 AttemptAnswer.selectedOptionIndex` được so
sánh trong `class.k9`, nhưng không có invariant đảm bảo chúng thuộc range của
`Question.options`.

**Cần làm:** yêu cầu ít nhất hai options và index thuộc
`[0, options.size)`.

### 3.8 `sample_008` — Hospital appointment

#### Major — `Reminder.send()` thiếu postcondition

`class.k7` chỉ yêu cầu `isSent = false` trước `send()`; không có rule đặt
`isSent = true`. Model vì vậy chưa khóa được “gửi đúng một lần”.

**Cần làm:** thêm postcondition `send() sets isSent = true` và chốt behavior khi
appointment được reschedule sau khi reminder đã gửi.

#### Major — `sendAt` mâu thuẫn định nghĩa immutable derived snapshot

`c6 Reminder.sendAt` có `isDerived: true`, nhưng `class.k6` nói field được
recompute mỗi khi slot thay đổi. README hiện định nghĩa derived attribute là
“persisted, immutable calculated snapshot”.

**Cần làm:** đổi policy thành calculated value được giữ đồng bộ, hoặc thay lifecycle
của Reminder để mỗi snapshot thật sự immutable.

### 3.9 `sample_009` — Ride hailing

#### Major — state transition postconditions chưa đầy đủ

- `c8 RideRequest.cancel()/expire()`: `class.k5` chỉ có precondition, không đặt
  `CANCELLED`/`EXPIRED`.
- `c9 Trip.start()`: `class.k6` không đặt `IN_PROGRESS` và `startedAt`.
- `c9 Trip.complete()`: `class.k7` tạo timestamps/Fare nhưng không đặt
  `status = COMPLETED`.

**Cần làm:** bổ sung postcondition đầy đủ cho từng transition.

#### Major — Apply Promo Code chưa có tác động trong class model

Có `uc12 Apply Promo Code`, `c11 Payment.amount`, `c12 PromoCode`, và relation
`e13`, nhưng không method/constraint nào thực sự áp discount vào amount hoặc chốt
range/validity của promo.

**Cần làm:** thêm `Payment.applyPromo(...)` hoặc rule derivation/postcondition cho
amount, cùng điều kiện `isValid()` và `discountPercent`.

#### Minor — `estimatedFare` không theo derived-data policy

Requirements nói hệ thống tính estimate từ route/map, nhưng
`c8 RideRequest.estimatedFare` là plain attribute.

**Cần làm:** đánh dấu `isDerived` và thêm derivation constraint, hoặc thu hẹp policy
để external-calculation snapshots không bị coi là derived.

### 3.10 `sample_010` — Gym

#### Major — `isExpired()` tự mâu thuẫn khi membership frozen

`class.k3` vừa định nghĩa `isExpired() = today > endDate`, vừa nói một FROZEN
membership không bao giờ expire. Khi membership frozen qua `endDate`, công thức
vẫn trả `true`.

**Cần làm:** dùng công thức như
`status != FROZEN and today > endDate`, hoặc tách predicate “date đã qua” khỏi
state expiration.

## 4. Findings lịch sử ở schema, generator và linter

### 4.1 Major — chưa có living schema bằng Pydantic/JSON Schema

Thư mục `ml/schema/` và các file `models.py`, positive fixtures,
`test_schema.py` trong kế hoạch ban đầu chưa tồn tại. Handwritten `lint()` hiện vừa
phải kiểm tra shape vừa kiểm tra semantic rules nên rất dễ crash hoặc bỏ lọt.

**Cần làm:** tạo Pydantic models làm lớp parse/shape validation; để `lint()` chỉ
kiểm tra các rule liên trường/UML mà type system không biểu diễn được.

### 4.2 Major — `lint()` không phải total validator

Các case đã tái hiện:

- xóa top-level `class` -> `KeyError 'class'`;
- xóa required member như actor `name` -> `KeyError`;
- wrong container type có thể tạo `TypeError` thay vì danh sách validation errors.

Linter kiểm tra extra keys nhưng chưa kiểm tra required keys và container types
trước khi index trực tiếp.

**Cần làm:** mọi JSON value phải cho ra structured validation result có path; input
sai không được làm validator crash.

### 4.3 Major — README/schema promises chưa được enforce

Các mutation hiện vẫn trả `lint() == []`:

- cho static `defaultValue` là number/object thay vì string;
- thêm `isDerived: true` nhưng không có derivation constraint tương ứng;
- đổi sample có 6 class thành `size = "large"`;
- đặt `usecase.system = {"name": "", "junk": 1}`.

Ngoài ra `domain` và `system.name` chưa được kiểm tra non-empty/type. `size` mới chỉ
được kiểm tra là enum, chưa đối chiếu công thức class-count trong README.

### 4.4 Major — derived-data policy chưa đủ cho dữ liệu thực tế

Định nghĩa “persisted, immutable calculated snapshot” hiện xung đột với:

- `sample_004.ParkingTicket.fee`: null trước một bước lifecycle;
- `sample_005.Invoice.subtotal/discount/total`: recalculated sau mỗi thay đổi;
- `sample_008.Reminder.sendAt`: recomputed khi reschedule.

Đồng thời linter cấm `isDerived && isNullable`, nên không thể biểu diễn một
calculated field chưa có giá trị trước một event.

**Cần làm:** chốt một mô hình rõ ràng, ví dụ tách:

- computed-on-read method;
- persisted calculated field có thể được recompute;
- immutable snapshot sau một lifecycle event.

Nếu giữ một field duy nhất, README và validator phải mô tả được nullability và
thời điểm được phép recompute.

### 4.5 Major — schema parameter chưa biểu diễn optional/nullable

Attribute có `isNullable`, nhưng method parameter chỉ có `name` và `type`. Điều này
đã gây mismatch ở command value của sample 006 và khiến optional comment của
`sample_003.Order.rate(...)` không thể biểu diễn chính xác trong signature.

**Cần làm:** thêm `isNullable`/`isOptional` cho param hoặc chốt type grammar như
`float?`; sau đó bump schema version nếu shape thay đổi.

### 4.6 Minor — type system vẫn là free-form string

Linter chỉ kiểm tra type không rỗng. Chưa có grammar/canonicalization cho primitive,
generic, nullable và user-defined types. Các output tương đương như `Room[]`,
`List<Room>` và `list[Room]` có thể bị chấm khác nhau.

**Cần làm:** chốt type vocabulary + parser/canonical form trước khi viết F1 cho
attributes, params và return types.

### 4.7 Minor — một số graph invariant chưa được kiểm tra

Các khoảng trống còn lại gồm:

- cycle trong actor/use-case generalization;
- semantic duplicate relation trong use-case diagram;
- type/non-empty rule cho optional relation `label`;
- unexpected extra `sample_*.json` không thuộc source-of-truth không bị
  `--check` báo.

Các case này chưa làm hỏng 10 file hiện tại, nhưng nên có validator/test trước khi
nhận output không tin cậy từ LLM.

## 5. Findings lịch sử ở tests và split manifest

### 5.1 Major — `test_lint.py` không phải pytest test hợp lệ

File chạy toàn bộ assertions và `sys.exit()` ở module scope. Khi pytest import file,
nó kết thúc process trong collection và báo error dù standalone runner in ra
29/29 PASS.

**Cần làm:** chuyển mutation cases thành `@pytest.mark.parametrize`, đặt CLI runner
trong `if __name__ == "__main__":`, và bảo đảm pytest exit code `0`.

### 5.2 Major — chưa có positive fixture test cho 10 canonical JSON

Mutation runner chỉ deepcopy in-memory `sample_009`; nó không tự mở lần lượt
10 canonical JSON và assert parse + `lint() == []`.

**Cần làm:** test parametrized cho mọi `sample_*.json`, cùng test JSONL/canonical
drift hoặc gọi `--check` trong CI.

### 5.3 Major — negative assertions chưa chứng minh đúng rule bị bắt

Mỗi mutation hiện chỉ assert `bool(errors)`. Một mutation vẫn có thể PASS vì một
error ngoài ý muốn. Errors cũng chỉ là string, chưa có stable code/path.

**Cần làm:** trả structured error (`code`, `path`, `message`) và assert đúng
code/path cho từng mutation. Lookup test fixture bằng ID/name thay vì index như
`classes[9]` để test không vỡ khi reorder.

### 5.4 Major — manifest đúng hiện tại nhưng chưa được CI bảo vệ

`generate_and_lint.py` và `test_lint.py` không đọc `split_manifest.json`. Nếu một ID
sau này xuất hiện trong cả few-shot và test, hoặc manifest thiếu/thừa ID, CI vẫn
có thể xanh.

**Cần làm:** test tối thiểu:

1. mọi ID manifest tồn tại trong canonical samples;
2. mọi canonical ID xuất hiện đúng một lần;
3. `few_shot`, `test_seed`, `train` pairwise disjoint;
4. schema/dataset version khớp;
5. train/few-shot/test loader bắt buộc dùng manifest thay vì toàn bộ JSONL.

### 5.5 Minor — test seed chưa có sample `small`

Sample small duy nhất (`sample_001`) đang ở few-shot. Bảy test seed chỉ có medium
và large, nên baseline hiện không đo được chất lượng trên yêu cầu small.

**Cần làm:** trước evaluation chính thức, thêm ít nhất một held-out small sample;
không chuyển bản dịch/biến thể cùng semantics sang split khác.

### 5.6 Minor — wording “test samples never used in prompts” chưa chính xác

Khi evaluation, requirements của chính test sample bắt buộc được đưa vào inference
prompt. Điều phải cấm là dùng test sample làm demonstration/few-shot hoặc train.

**Cần làm:** đổi rule thành “test samples are never used as demonstrations or
training examples”.

## 6. Findings lịch sử ở README, identity và visualization

### 6.1 Major — README đang tuyên bố test mạnh hơn implementation

Câu “29 negative mutation tests confirm the linter rejects every loophole listed
in the audit” chưa đúng vì các mutation ở mục 4.3 vẫn lọt, pytest còn fail khi
collect, và required-key errors có thể crash.

**Cần làm:** chỉ tuyên bố đúng 29 rule đang được test, hoặc bổ sung toàn bộ tests
trước khi giữ câu khẳng định này.

### 6.2 Major — member identity policy mâu thuẫn method overloading

README nói class members được nhận diện bằng name và uniqueness đã enforce. Nhưng
linter cho phép hai method cùng name nếu parameter types khác nhau; identity thật
của method hiện là signature, không phải name.

**Cần làm:** ghi method identity là `(ownerClassId, name, parameterTypes)` hoặc thêm
member UUID khi editor cần edit/merge ổn định.

### 6.3 Major — gallery/PUML/SVG vẫn là dữ liệu trước v1.1

Dấu hiệu drift đã kiểm tra:

- `sample_008_class.puml` vẫn có `TimeSlot.isBooked`;
- `sample_009_class.puml` vẫn có `TripStatus.REQUESTED`;
- `sample_010_usecase.puml` chưa có Cancel/Freeze/Unfreeze;
- `sample_006` gallery chưa có `DeviceCommand`.

Vì vậy gallery hiện tại không được dùng để duyệt tính đúng đắn của JSON v1.1.

### 6.4 Major — visualizer chưa hiển thị phần semantic quan trọng

`visualize_samples.py` chưa trình bày đầy đủ:

- `constraints[]` và category/target;
- `isNullable`;
- `isDerived`;
- `defaultValue` trong mọi view;
- debug IDs cần để đối chiếu finding.

PlantUML source cũng chưa được render bằng PlantUML thật trong validation step;
SVG hiện tại do renderer riêng tạo nên không chứng minh `.puml` hợp lệ.

**Cần làm:** nâng visualizer, regenerate toàn bộ gallery, và coi PlantUML render
failure là CI failure.

### 6.5 Minor — README command context chưa rõ

README từng đưa lệnh `python3 generate_and_lint.py` nhưng không nói phải đổi vào
thư mục schema. Tài liệu hiện dùng đường dẫn đầy đủ từ repository root.

### 6.6 Minor — source còn trailing whitespace

`generate_and_lint.py:698` vẫn kết thúc bằng một space. Vì dòng này đã nằm trong
HEAD, `git diff --check` trên working tree mới có thể không báo lại; cần xóa trực
tiếp và thêm whitespace check cho source trong CI.

## 7. Các finding v1.0 đã xác nhận Resolved

Những mục dưới đây không còn là lỗi mở:

- **001:** overdue guard dựa trên thời gian, availability chuyển thành method,
  bỏ `canBorrow()`, mô tả Manage Catalog đã khớp.
- **002:** Refund Payment là conditional `extend`, giới hạn một succeeded payment,
  cancel hỗ trợ PENDING/CONFIRMED.
- **003:** thêm Cancel Order/Preparing/menu update, hoàn chỉnh các transition chính,
  rating 1–5 đã có trong requirements.
- **004:** timeline exit/payment/barrier và grace-period formula đã sửa; vehicle
  subtype input đã rõ; occupancy chuyển thành method.
- **005:** Confirm Reservation, cancel-before-Stay, Search include, Stay/InvoiceLine
  multiplicities và room-charge lines đã sửa.
- **006:** conditional automation execution, Smart Device links, RuleAction–Device
  association và `DeviceCommand` enum đã có.
- **007:** bỏ Registered User actor giả, actor links trực tiếp, ACTIVE enrollment,
  certificate completion, soft delete/authorization và scoring snapshots đã sửa.
- **008:** TimeSlot reuse, Reminder cardinality và Department aggregation
  multiplicities đã sửa.
- **009:** Request/Trip cancellation guards, atomic accept, enum dependency,
  cash/gateway split, rating condition/comment và document types đã sửa.
- **010:** Freeze/Unfreeze requirements/use cases, renew/check-in/capacity và class
  booking cancellation rules đã sửa.
- Static attributes, aggregation, constraint categories, ID formats, closed key
  sets chính, semantic multiplicity và enum dependency đã có coverage trong batch.
- Generator hiện dùng script directory làm default output, UTF-8 I/O, không ghi khi
  lint có lỗi, có `--output-dir` và `--check` để phát hiện canonical drift.

## 8. Kế hoạch xử lý lịch sử (đã hoàn tất)

### P0 — trước khi dùng 001/003/007 làm few-shot

1. Sửa toàn bộ finding Major trong `sample_001`, `sample_003`, `sample_007`.
2. Chốt lại derived-data policy và parameter nullability.
3. Bảo đảm label nào cũng suy ra được từ requirements, không hard-code chi tiết
   không có trong input.

### P1 — trước baseline/test seed chính thức

1. Sửa các finding Major còn lại trong 002/004/006/008/009/010.
2. Viết Pydantic models + positive fixture tests cho 10 JSON.
3. Chuyển mutation suite sang pytest và assert stable code/path.
4. Thêm manifest validation vào CI.
5. Regenerate gallery và review bằng mắt toàn bộ 10 sample.

### P2 — trước khi khóa dataset version

1. Xử lý các finding Minor hoặc ghi rõ quyết định policy nếu cố ý giữ.
2. Chạy lại generator check, pytest, manifest tests và PlantUML render validation.
3. Nếu chỉ sửa nội dung data mà không đổi shape, bump `datasetVersion`; nếu thêm
   field/schema rule như nullable parameter, bump cả `schemaVersion`.
4. Chỉ đánh dấu frozen sau khi working tree không còn drift và tất cả quality gates
   đều xanh.

## 9. Acceptance checklist khi đóng băng `samples-v1.5`

- [x] 11 canonical JSON parse được qua Pydantic schema v1.2.
- [x] Mỗi positive fixture trả `lint() == []`.
- [x] Mỗi negative fixture fail đúng `code` và `path` mong đợi.
- [x] `pytest` collect/run thành công: `74 passed`, exit code `0`.
- [x] Generator, 11 JSON rời và JSONL không drift; không có sample file lạ.
- [x] Manifest disjoint, exhaustive, version-matched và được test/freeze loader kiểm tra.
- [x] Không còn Major semantic finding trong bất kỳ few-shot/test seed nào.
- [x] Gallery được regenerate từ JSON version hiện tại (`samples-v1.5`, đủ 11 mẫu).
- [x] Constraints, nullable/derived/static/default values và IDs nhìn thấy khi review.
- [x] PlantUML sources render thành công (PlantUML 1.2026.8, 22/22 sơ đồ).
- [x] Chủ dự án đã duyệt trực quan toàn bộ gallery.
- [x] `git diff --check` xanh và source scan không còn trailing whitespace.
- [x] `freeze_dataset.py --check` khớp toàn bộ hash đã khóa.

## 10. Freeze record

- Ngày đóng băng: `2026-09-16`.
- Schema: `1.2`; dataset: `samples-v1.5`; sample count: `11`.
- Fingerprint: `7e0279f7753642a638155b8e901febf3b7c5a237d6a85e5c09c14e82627445cc`.
- Bản ghi máy đọc được và từng hash thành phần nằm trong `freeze_manifest.json`.
- Việc khóa ở mức file đã hoàn tất. Git commit/tag là mốc phát hành riêng và
  không thuộc lần thực hiện này.

Toàn bộ checklist đã đạt; bộ 11 mẫu hiện là frozen golden seed. Nếu một gate đỏ
hoặc fingerprint thay đổi mà chưa bump version và duyệt lại, trạng thái frozen
không còn hợp lệ.

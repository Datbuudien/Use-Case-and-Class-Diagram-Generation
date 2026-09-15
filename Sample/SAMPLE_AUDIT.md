# Audit bộ 10 UML samples — schema v1.0

> Trạng thái kiểm tra: 2026-09-15. Tài liệu này mô tả **các vấn đề còn mở của
> dữ liệu hiện tại**, sau vòng sửa từ v0 lên v1.0. Các finding v0 đã giải quyết
> không còn được trình bày như lỗi đang tồn tại.

## 1. Kết luận nhanh

Các kiểm tra cơ học hiện đã đạt:

- Cả 10 file JSON parse được và trả về `lint() == []`.
- `samples.jsonl` có đúng 10 records và khớp với 10 file JSON rời.
- `schemaVersion: "1.0"` có ở sample, Use Case Diagram và Class Diagram.
- Mọi relation trong từng diagram có ID và không trùng ID.
- Bảng số lượng UC/class/constraint và nhãn `size` trong `README.md` khớp dữ liệu.
- Coverage hiện có 5 static attributes, 3 aggregations, 14 protected attributes,
  1 package method, 27 optional attributes và 72 constraints.

Phần lớn finding của audit v0 đã được sửa. Tuy nhiên, bộ mẫu **chưa nên được khóa
thành golden dataset cuối cùng** vì vẫn còn lỗi ngữ nghĩa, lifecycle, policy và
tooling được liệt kê bên dưới.

### Ý nghĩa mức độ

- **Critical:** mâu thuẫn trực tiếp với requirements/UML; chặn việc dùng mẫu làm
  ground truth.
- **Major:** có thể tạo ground truth sai hoặc làm metric/model học một quy tắc không
  nhất quán; nên sửa trước baseline chính thức.
- **Minor:** điểm mơ hồ hoặc thiếu nhất quán; cần chốt policy nhưng không nhất thiết
  chặn smoke test.

`lint() == []` chỉ chứng minh các quy tắc mà linter hiện biết. Nó không chứng minh
mô hình nghiệp vụ đúng, đầy đủ hoặc là thiết kế duy nhất hợp lệ.

## 2. Quy ước đang sử dụng

- `include`: base use case → included use case.
- `extend`: extending use case → base use case; phải có `condition`.
- Actor generalization: actor chuyên biệt → actor tổng quát.
- `inheritance`: class con → class cha.
- `realization`: class triển khai → interface.
- `composition`/`aggregation`: whole ở `from`, part ở `to`; diamond ở `from`.
- `fromMultiplicity` được vẽ tại đầu `from`; `toMultiplicity` tại đầu `to`.

Linter chỉ kiểm tra một phần cấu trúc của các quy ước này. Nó không thể tự suy ra
đâu thực sự là base/extension, whole/part hoặc hành vi bắt buộc theo nghiệp vụ.

## 3. Các vấn đề còn mở theo từng sample

### sample_001 — Library Management

#### Major

1. **Guard đóng Loan phụ thuộc vào status có thể bị stale.**

   Constraint hiện là:

   ```text
   close() succeeds only if status is not OVERDUE or the associated Fine is paid.
   ```

   Nếu hiện tại đã quá `dueDate` nhưng status vẫn là `ACTIVE`, `close()` có thể đi
   qua mà chưa trả Fine. Nên dùng trực tiếp:

   ```text
   close() succeeds only if !isOverdue() or the associated Fine is paid.
   ```

   Nếu vẫn lưu `OVERDUE`, cần thêm invariant/quy trình đồng bộ status với thời gian.

2. **`BookCopy.isAvailable` là dữ liệu dẫn xuất nhưng đang được lưu.**

   Availability đã có thể suy ra từ rule “không quá một Loan chưa có
   `returnDate`”. Lưu thêm `isAvailable` tạo hai nguồn sự thật, trái policy
   “derived data is not stored”. Nên đổi thành `isAvailable(): boolean` hoặc bổ
   sung cơ chế đánh dấu derived trong schema.

#### Minor

1. Description `Manage Catalog` nói “add, update or remove titles and copies”, rộng
   hơn requirements chỉ nêu add title, register copy và remove damaged copy. Nên
   viết đúng ba thao tác hoặc bổ sung requirement cho update/remove tổng quát.
2. `Member.canBorrow()` chưa có requirement/constraint định nghĩa eligibility.
   Nên bỏ method hoặc bổ sung quy tắc xác định kết quả.

### sample_002 — Cinema Ticket Booking

#### Major

1. **Cancel luôn include Refund dù booking có thể chưa thanh toán thành công.**

   `Booking` có thể `PENDING` và có `0..*` payment attempts, nhưng `Cancel Booking
   include Refund Payment` khiến mọi lần hủy đều bắt buộc refund. Chọn một trong hai:

   - chỉ cho cancel booking `CONFIRMED` có một successful payment; hoặc
   - đổi `Refund Payment` thành `extend Cancel Booking` với condition
     `a succeeded payment exists`.

2. **Chưa ngăn nhiều payment cùng thành công.**

   Quan hệ `0..*` phù hợp để lưu retries, nhưng cần invariant:

   ```text
   A Booking has at most one Payment with status SUCCEEDED.
   ```

   Nếu không, booking có thể bị charge nhiều lần và `refund()` không biết giao dịch
   nào phải hoàn.

### sample_003 — Online Food Delivery

#### Major

1. **Traceability của thao tác menu/delivery status chưa hoàn chỉnh.**

   Requirements có “edit menu item” nhưng `MenuItem` chưa có method update/edit.
   `Delivery.markPickedUp()` và `markDelivered()` cũng chưa có constraint nói rõ
   chúng chuyển `Order.status` thành `DELIVERING`/`DELIVERED`. Cần thêm operation
   sửa MenuItem và các transition tương ứng, kể cả transition sang `PREPARING`.

2. **Thang rating 1–5 đang được tự thêm vào ground truth.**

   Constraint có `1 <= stars <= 5` nhưng requirements chỉ nói “rate an order”. Cần
   thêm “from one to five stars” vào requirements hoặc bỏ constraint.

#### Minor

1. `MenuItem.enable()` không xuất hiện trong requirements (chỉ có add, edit,
   disable).
2. `Order.cancel()` không có user story tương ứng; requirements chỉ liệt kê trạng
   thái `CANCELLED`. Hoặc bổ sung hành vi cancel vào requirements, hoặc bỏ method.

### sample_004 — Parking Lot

#### Major

1. **Timeline tính phí, thanh toán và exit đang mâu thuẫn.**

   Một constraint nói `exitTime` và `fee` null cho tới khi vehicle exits; constraint
   khác yêu cầu có Payment bằng `fee` trước khi barrier mở. `fee` phải tồn tại trước
   khi thanh toán. Nên định nghĩa chuỗi rõ:

   ```text
   request exit → set exitTime → calculate fee → record payment → close ticket/open barrier
   ```

   Sau đó đổi wording thành “null until the exit process starts”, không phải “until
   the vehicle exits”.

2. **Công thức 15 phút miễn phí chưa xác định rõ.**

   `hourlyRate * hours rounded up` không nói có trừ 15 phút hay chỉ dùng 15 phút như
   grace threshold. Cần chọn và ghi công thức chính xác, ví dụ:

   ```text
   ceil((durationMinutes - 15) / 60) * hourlyRate
   ```

   hoặc nói rõ sau phút 15 sẽ tính toàn bộ duration. Schema cũng chưa lưu giá trị
   `FREE_MINUTES = 15`; nó chỉ có tên/type/static.

3. **Lượt đỗ miễn phí vẫn bị ép phải có Payment.**

   Khi `fee == 0`, rule hiện vẫn yêu cầu `ParkingPayment`. Cần quy định Payment chỉ
   bắt buộc khi `fee > 0`, hoặc nói rõ hệ thống luôn tạo zero-value payment record.

4. **Chưa đủ dữ liệu ánh xạ Car sang COMPACT/LARGE.**

   Requirements chỉ phân vehicle thành car/motorbike nhưng spot có
   compact/large/motorbike. `Car.isCompact` là giả định tự thêm. Cần bổ sung cách
   phân loại vào requirements hoặc đổi mô hình spot-matching.

#### Minor

1. `ParkingSpot.isOccupied` có thể suy ra từ active ticket, trái derived-data policy.

### sample_005 — Hotel Reservation

#### Major

1. **Reservation lifecycle còn cho phép cancel sau check-in.**

   Cancellation được phép với `PENDING` hoặc `CONFIRMED`; check-in mở Stay nhưng
   Reservation vẫn `CONFIRMED` tới lúc Stay đóng. Vì vậy một reservation đang có
   active Stay vẫn có thể cancel. Cần:

   ```text
   cancellable = PENDING or (CONFIRMED and no Stay exists)
   ```

   Đồng thời cần định nghĩa rõ transition `PENDING → CONFIRMED`. Nếu đây là policy
   ground truth, nên ghi trong requirements chứ không chỉ trong constraint.

#### Minor

1. **`ServiceRequest–InvoiceLine` đang quá chặt ở `1–1`.**

   Requirements chỉ bảo đảm mỗi ServiceRequest tạo đúng một InvoiceLine; nó không
   nói mọi InvoiceLine đều đến từ ServiceRequest vì invoice còn có tiền phòng/phụ
   phí. Multiplicity ở đầu ServiceRequest nên là `0..1`, đầu InvoiceLine là `1`,
   hoặc class phải đổi tên thành `ServiceChargeLine` nếu thật sự muốn `1–1`.

2. `Make Reservation include Search Rooms` chỉ đúng nếu mọi luồng đặt phòng bắt
   buộc thực hiện search. Cần ghi rõ requirement hoặc bỏ `include`.
3. `Invoice.subtotal/discount/total` được lưu dù có thể dẫn xuất, mâu thuẫn với câu
   “derived data is not stored” trong README. Cần sửa model hoặc nới policy để cho
   phép persisted calculation snapshots.

### sample_006 — Smart Home IoT

#### Critical

1. **`Evaluate Automation Rule include Control Device` sai ngữ nghĩa.**

   `include` khiến Control Device luôn chạy mỗi lần evaluate, trong khi condition có
   thể false và class constraint nói chỉ execute khi rule enabled + condition true.
   Mô hình sạch hơn:

   ```text
   Execute Rule Actions extend Evaluate Automation Rule
     [rule enabled and condition true]
   Execute Rule Actions include Control Device
   ```

#### Major

1. **Smart Device đang nối sai use case.**

   Smart Device phải tham gia `Control Device`, kể cả lúc homeowner điều khiển trực
   tiếp. Hiện nó chỉ nối `Evaluate Automation Rule` và `Report Energy Reading`.
   Nên thêm `Smart Device → Control Device`; bỏ liên kết Evaluate nếu không có một
   tương tác riêng cần mô tả.

2. **`RuleAction ◇ Device` dùng aggregation không đúng nghĩa.**

   Device chỉ là target được RuleAction tham chiếu; nó không phải part của
   RuleAction. Đổi relation `e6` thành association. Coverage aggregation vẫn còn ở
   sample 002 và 008, không cần ép sample này dùng aggregation.

#### Minor

1. `RuleAction.command: String` vẫn khá yếu; nếu task yêu cầu detail cao, nên dùng
   command enum/subtypes cùng typed parameters. Đây là lựa chọn scope, không phải
   blocker.

### sample_007 — E-Learning Platform

#### Major

1. **Actor inheritance cấp thêm hành vi không có trong requirements.**

   Student, Instructor và Admin specialize Registered User; Registered User nối
   `Browse Courses` và `Post in Forum`. Vì vậy Instructor/Admin thừa hưởng Browse,
   còn Admin thừa hưởng Post, trong khi requirements chỉ nói Student browse và
   Student/Instructor post. Nên nối trực tiếp:

   ```text
   Student → Browse Courses
   Student → Post in Forum
   Instructor → Post in Forum
   ```

   rồi bỏ hai association khỏi Registered User. Có thể giữ actor cha chỉ cho hành
   vi thực sự chung. `ForumPost.author` cũng cần constraint role Student/Instructor.

2. **ACTIVE-enrollment rule chưa áp dụng đủ.**

   Rule hiện chỉ bảo vệ Watch Lesson. Take Quiz, Submit Assignment, QuizAttempt và
   Submission chưa yêu cầu Enrollment `ACTIVE`, nên cancelled/completed enrollment
   vẫn có thể thực hiện. Cần constraint ở cả use case và class tương ứng.

3. **Certificate chưa gắn kín với lifecycle completion.**

   Use case nói certificate cho completed enrollment, nhưng pass final quiz mới chỉ
   cho phép tạo Certificate; không có rule gọi `Enrollment.complete()`. Cần nói pass
   final quiz chuyển Enrollment sang `COMPLETED` trước khi cấp Certificate, hoặc bỏ
   chữ “completed” khỏi description.

4. **Thiếu hành vi delete account trong Class Diagram.**

   `Manage Users` yêu cầu suspend, delete và change role; `User` chỉ có `suspend()`
   và `changeRole()`. Thêm `delete()`/`deletedAt` cùng authorization constraint hoặc
   bỏ delete khỏi requirements.

#### Minor

1. `QuizAttempt.grade()` gợi ý chấm thủ công, trái “scored automatically”; nên đổi
   thành `calculateScore()` hoặc `submit()`.
2. `AttemptAnswer.isCorrect` và `QuizAttempt.score` được constraint định nghĩa là
   derived nhưng lại được lưu như attribute thường. Cần đánh dấu derived, tính bằng
   method hoặc nói rõ đây là immutable scoring snapshots được persist.

### sample_008 — Hospital Appointment

#### Major

1. **TimeSlot không tái sử dụng được sau appointment cancelled.**

   `Appointment → TimeSlot [0..1 | 1]` giới hạn một TimeSlot có tối đa một
   Appointment trong toàn lịch sử. Nhưng constraint `isFree()` chỉ coi
   SCHEDULED/RESCHEDULED là chiếm slot. Một cancelled appointment vẫn giữ link và
   ngăn booking mới theo multiplicity. Hai cách sửa:

   - đổi đầu Appointment thành `0..*`, giữ đầu TimeSlot là `1`, rồi dùng constraint
     “tối đa một appointment active trên một slot”; hoặc
   - bỏ link khi cancel và lưu lịch sử slot cũ ở chỗ khác.

#### Minor

1. Reminder relation cho phép `0..1`, còn use-case constraint nói “Exactly one
   reminder per appointment”. Giữ `0..1` thì wording phải phản ánh lifecycle; dùng
   `1` nếu Reminder được tạo đồng thời với Appointment.
2. `Department → Doctor [1 | 1..*]` ép mọi Department có ít nhất một Doctor, trong
   khi requirements chỉ bảo đảm mỗi Doctor thuộc một Department. Đổi phía Doctor
   thành `0..*` hoặc bổ sung requirement.
3. Composition `Patient → MedicalRecord` cần được chốt theo retention policy. Nếu
   xóa tài khoản Patient mà hồ sơ y tế vẫn phải lưu, association phù hợp hơn
   composition.

### sample_009 — Ride Hailing

#### Major

1. **Cancellation lifecycle của RideRequest/Trip chưa khép kín.**

   `RideRequest.cancel()` được phép cả khi `ACCEPTED`, trong khi `Trip.cancel()` chưa
   có guard và không có rule đồng bộ hai status. Nên chọn rõ:

   - `RideRequest.cancel()` chỉ khi `PENDING`;
   - `Trip.cancel()` chỉ khi `ACCEPTED` và trước `start()`; hoặc
   - một transaction cập nhật atomically cả Request và Trip sau acceptance.

2. **Thiếu dependency cho enum được dùng trong Rider.**

   `Rider.defaultPaymentMethod: PaymentMethod` tồn tại nhưng không có dependency
   `Rider → PaymentMethod`, trái policy README “mọi enum attribute đều có
   dependency”. Linter hiện không phát hiện chiều thiếu này.

3. **CASH và Payment Gateway chưa nhất quán.**

   Requirements/Use Case Diagram cho mọi `Pay Fare` đi qua Payment Gateway nhưng
   `PaymentMethod` có `CASH`. Cần nói card/wallet qua gateway còn cash được hệ thống
   ghi nhận riêng, rồi biến gateway thành nhánh có điều kiện; hoặc bỏ CASH.

#### Minor

1. Requirements nói rating “with a comment”, nhưng `Rating.comment` được đánh dấu
   `isOptional: true`. Bỏ optional hoặc đổi requirements thành “an optional comment”.
2. Chưa có constraint `Trip.status == COMPLETED` trước khi tạo Rating; “after the
   trip” mới chỉ nằm trong prose/description.

### sample_010 — Gym Membership

#### Major

1. **`Membership.freeze()/unfreeze()` không có trong requirements/use cases.**

   Không actor nào được chỉ định có quyền thực hiện hai hành vi này, trái policy
   “không thêm method requirements không nhắc”. Hoặc bỏ methods, hoặc thêm
   requirement + use case + actor/authorization.

#### Minor

1. `Member.checkIn(): CheckInRecord` có return type bắt buộc, nhưng constraint nói
   chỉ tạo record khi membership active. Cần nói method fail/throw khi inactive hoặc
   trả `Optional<CheckInRecord>`/result type.
2. `Membership.renew(plan)` chưa có postcondition cập nhật `endDate` và chuyển
   status về `ACTIVE`.
3. Quan hệ giữa `ACTIVE`, `FROZEN`, `EXPIRED`, `endDate` và trường hợp hết hạn
   trong lúc frozen chưa được định nghĩa đầy đủ.
4. Nên có constraint `GymClass.capacity > 0`.

## 4. Các vấn đề xuyên suốt về schema và policy

### Major

1. **Chưa có Pydantic/JSON Schema làm đặc tả thực thi.**

   `generate_and_lint.py` hiện là handwritten linter, chưa thay thế `models.py`,
   fixture tests và negative tests. Nó giả định nhiều key/type tồn tại; dữ liệu sai
   shape có thể gây `KeyError` thay vì validation error có đường dẫn rõ ràng.

2. **Relation IDs chỉ ổn định khi thứ tự không đổi.**

   `UCD()` và `CD()` tạo `r1..rN`/`e1..eN` bằng `enumerate()`. Chèn hoặc reorder
   relation sẽ đổi identity các cạnh phía sau. Fixture bất biến có thể dùng ID này,
   nhưng editor/Yjs runtime phải cấp UUID/ULID một lần và giữ nguyên khi sửa.

3. **Chưa có machine-readable split manifest.**

   README mới chỉ “suggested split”, trong khi `samples.jsonl` gộp few-shot và test
   seeds. Điều này dễ gây leakage nếu pipeline vô tình dùng toàn bộ JSONL để train.
   Cần `split_manifest.json` hoặc các file split riêng, được commit trước khi sinh
   dataset lớn.

4. **Constraint vẫn là free-form text.**

   Chưa có policy cách đặt tên, chuẩn hóa, so khớp hay metric đánh giá constraints.
   Nếu constraint là một phần ground truth, cần định nghĩa ít nhất category/target
   và cách chấm semantic match; nếu không, F1 sẽ bỏ qua phần business rules quan
   trọng nhất.

5. **Policy “derived data is not stored” đang quá tuyệt đối và bị vi phạm.**

   Các mẫu vẫn lưu `BookCopy.isAvailable`, `ParkingSpot.isOccupied`, invoice totals,
   quiz score/isCorrect... Cần một trong ba hướng:

   - bỏ field dẫn xuất;
   - thêm `isDerived: true`; hoặc
   - sửa policy để cho phép persisted/immutable calculated snapshots có giải thích.

6. **Static constants chưa có value/default.**

   `FREE_MINUTES`, `HOURS_BEFORE`, `DAILY_RATE`, `PER_KM_RATE` mới mô tả tên/type;
   một số constraint lại phụ thuộc giá trị cụ thể. Cần field `defaultValue`/`value`
   hoặc ghi literal rõ trong constraint.

7. **Chưa có Vietnamese-input → English-output fixture.**

   Đây là chủ ý của batch hiện tại, không phải lỗi dữ liệu English. Nhưng trước khi
   tuyên bố hỗ trợ input tiếng Việt, cần golden fixtures/few-shot/test cases riêng và
   tách chúng đúng split.

### Design decisions cần chốt

1. `isOptional` có nghĩa attribute có thể vắng khỏi object hay giá trị có thể null?
   Nên tách/định nghĩa rõ `required` và `nullable` nếu hai nghĩa khác nhau.
2. Attributes, methods và params chưa có stable ID. Nếu editor cho cộng tác sửa
   granular các member này trong Yjs, index/name không phải identity đủ bền.
3. Actor/use-case/class names đang so trùng theo exact case. Cần quyết định `User`
   và `user` có bị coi là trùng sau normalization hay không.

## 5. Lỗ hổng đã kiểm chứng của linter

Các mutation sau hiện vẫn trả về `lint() == []`:

- xóa dependency tới enum đang được dùng làm attribute type;
- cho một enum `realization` một interface;
- tạo hai constraints trùng ID; và
- gán `"isStatic": "yes"` thay vì boolean.

Ngoài ra linter chưa kiểm tra đầy đủ:

- `isOptional`/`isStatic` phải là boolean;
- constraint ID unique và text không rỗng;
- realization source phải là class;
- mọi enum attribute usage phải có dependency tương ứng (hiện chỉ kiểm tra chiều
  ngược: dependency có attribute backing);
- method signature/parameter uniqueness và parameter types;
- tên class PascalCase, attribute/method camelCase, enum literal UPPER_SNAKE_CASE;
- ID format, metadata enums và unknown/extra fields;
- semantic multiplicity như `3..1` có lower bound lớn hơn upper bound; regex hiện
  chỉ kiểm tra hình thức;
- business direction/meaning của include, extend, aggregation và composition.

Script cũng in lỗi nhưng vẫn ghi output và exit code 0. CI vì vậy có thể xanh dù
samples lỗi. Chế độ check phải trả non-zero và không xuất dữ liệu khi có lỗi.

## 6. Vấn đề generator và nguồn dữ liệu

### Major

1. **Output chưa ép UTF-8.**

   `open("out/samples.jsonl", "w")` và `open(..., "w")` không truyền
   `encoding="utf-8"`. Trên Windows, lần regenerate thử đã làm ký tự `°` của
   sample 006 thành dữ liệu không đọc đúng như UTF-8; dữ liệu tiếng Việt sau này có
   thể ném `UnicodeEncodeError`. Mọi read/write dataset phải chỉ định UTF-8.

2. **Có nhiều nguồn sự thật dễ drift.**

   Dữ liệu tồn tại đồng thời trong code Python, 10 JSON và `samples.jsonl`. Main
   hiện lint objects trong code và ghi vào thư mục `out` theo current working
   directory; nó không kiểm tra canonical files theo mặc định. Cần chọn một source
   of truth hoặc có lệnh `--check` so sánh generated output với canonical artifacts.

3. **Đường dẫn output phụ thuộc current working directory.**

   Chạy ở repository root và chạy trong `Sample` tạo hai thư mục `out` khác nhau.
   README cần lệnh đầy đủ và script nên resolve path từ `__file__` hoặc nhận
   `--output-dir`.

4. **Generator vẫn ghi samples khi lint lỗi.**

   Cần collect tất cả errors, in báo cáo, exit non-zero và chỉ write khi toàn bộ
   batch hợp lệ.

### Minor

1. Per-sample `open()` trong `json.dump` không dùng context manager.
2. README dùng `python3`, nhưng trên máy Windows dự án hiện chạy chắc chắn bằng
   `py`; nên ghi cả hai lựa chọn hoặc dùng một task/script thống nhất.

## 7. Vấn đề README và visualization

### README

1. Dòng “all findings in the audit” đang quá mạnh; các finding ở mục 3 vẫn còn mở.
2. Heading “Direction conventions ... now enforced by lint” phải đổi thành
   “structural parts enforced by lint”; business semantics vẫn cần human review.
3. Policy “Every enum used as an attribute type gets a dependency edge” chưa được
   linter enforce theo chiều enum usage → dependency.
4. “Stable relation IDs” cần ghi rõ chỉ ổn định trong artifact không đổi; runtime
   phải dùng UUID/ULID hoặc identity được persist.
5. “Run generate_and_lint.py to regenerate + lint” cần nói rõ working directory,
   output directory, UTF-8 và việc canonical files có/không được overwrite.
6. “10 hand-verified samples” chỉ nên giữ sau khi các Critical/Major findings trong
   tài liệu này được giải quyết hoặc được ghi là quyết định thiết kế có chủ đích.

### Gallery/PlantUML/SVG

1. **Gallery hiện là bản v0 và đã stale so với JSON v1.0.** Phải regenerate trước
   khi dùng để review; nếu không người đọc sẽ thấy actor, relation, multiplicity và
   requirements cũ.
2. Visualizer không hiển thị `constraints[]`, trong khi đây là nơi chứa phần lớn
   business rules vừa bổ sung.
3. SVG không thể hiện `isOptional` hoặc `isStatic`; PlantUML mới chỉ thể hiện static,
   chưa biểu diễn optional rõ ràng.
4. Visualizer không làm nổi bật relation ID; điều này không bắt buộc cho UML nhưng
   cần một bảng/debug mode để kiểm tra multi-edge và Yjs identity.
5. Các `.puml` được sinh nhưng pipeline hiện chưa tự render/validate bằng PlantUML;
   SVG hiện tại là renderer Matplotlib riêng. Cần thêm PlantUML validation nếu
   PlantUML là một tầng kiểm tra dataset chính thức.

## 8. Thứ tự xử lý đề xuất

### P0 — trước khi dùng làm ground truth

1. Sửa sample 006: conditional execution, Smart Device association và bỏ
   `RuleAction ◇ Device`.
2. Sửa các lifecycle/invariant chính ở 002, 004, 005, 007, 008 và 009.
3. Quyết định và áp dụng nhất quán policy derived fields.
4. Cập nhật README để không tuyên bố mạnh hơn implementation.

### P1 — trước baseline/evaluation chính thức

1. Viết Pydantic models + schema fixtures + negative tests.
2. Bổ sung các linter checks ở mục 5 và làm CI fail khi lint lỗi.
3. Tạo machine-readable split manifest để khóa few-shot/test/train.
4. Sửa generator UTF-8, output path và source-of-truth workflow.
5. Chốt cách biểu diễn/chấm `constraints[]`.

### P2 — trước khi review bằng mắt/đưa vào báo cáo

1. Nâng visualizer để hiện constraints, optional/static và debug IDs.
2. Regenerate toàn bộ gallery từ JSON v1 mới nhất.
3. Thêm PlantUML render validation.
4. Bổ sung batch Vietnamese-input → English-output theo split không rò rỉ.

## 9. Cách kiểm tra sau mỗi lần sửa

1. Parse 10 canonical JSON bằng Pydantic/JSON Schema.
2. Chạy positive fixtures: tất cả phải parse và `lint() == []`.
3. Chạy negative fixtures: từng rule phải fail đúng error code/path.
4. So sánh canonical JSON, generated JSON và JSONL; không được drift.
5. Chạy linter với exit code non-zero nếu có bất kỳ error nào.
6. Sinh lại gallery và kiểm tra riêng 006, 007, 008, 009, 010.
7. Render `.puml` thực sự và coi lỗi PlantUML là validation failure.
8. Chỉ sau đó cập nhật trạng thái finding thành `Resolved` và khóa dataset version.

## 10. Cách xem trực quan hiện tại

Chạy từ repository root:

```powershell
py Sample/visualize_samples.py
```

Sau đó mở:

```text
Sample/visualizations/index.html
```

Lưu ý: cho tới khi visualizer được nâng cấp, vẫn phải đọc trực tiếp
`constraints[]`, `isOptional` và `isStatic` trong JSON; gallery chưa trình bày đầy
đủ các phần này.

# User study: vẽ tay vs AI + chỉnh

Thí nghiệm nhỏ (PLAN §9.2 mục 7): 8–10 sinh viên, cùng 3 đề, đo **thời gian hoàn thành** sơ đồ khi vẽ tay và khi để AI sinh rồi chỉnh, kèm **điểm SUS** cho từng cách làm.

## Thư mục

| File | Dùng cho | Ai xem |
|---|---|---|
| [`tasks/T1-small.md`](tasks/T1-small.md), [`T2-medium.md`](tasks/T2-medium.md), [`T3-large.md`](tasks/T3-large.md) | 3 đề bài | người tham gia (bản số, để copy được) |
| [`consent.md`](consent.md) | phiếu thông tin + đồng ý | người tham gia (in, ký) |
| [`sus.md`](sus.md) | phiếu SUS 10 câu | người tham gia (in 2 bản/người) |
| [`timing-sheet.md`](timing-sheet.md) | phiếu bấm giờ | người điều phối (in 1 bản/người) |
| [`facilitator-checklists.md`](facilitator-checklists.md) | checklist chấm sơ đồ (20 / 36 / 59 dòng) | chỉ người điều phối |
| [`data/`](data/) | `participants.csv`, `timing.csv`, `sus.csv` để nhập số liệu | người điều phối |
| [`score_study.py`](score_study.py) | tính thời gian, SUS, kiểm định → `results.md` | |
| [`check_novelty.py`](check_novelty.py), [`novelty-check.md`](novelty-check.md) | chứng minh 3 đề không có trong dataset | |

## Đề bài

| Đề | Domain | Cỡ | Kiểu văn bản | Classifier tham chiếu | Trần thời gian |
|---|---|---|---|---:|---:|
| T1 | Vườn rau cộng đồng (thuê luống theo mùa vụ) | small | đoạn văn | 7 | 15 phút |
| T2 | Trạm cứu hộ và nhận nuôi thú cưng | medium | danh sách đánh số | 13 | 30 phút |
| T3 | Ngân hàng thực phẩm từ thiện | large | user stories | 19 | 45 phút |

- Cỡ theo đúng quy tắc của dataset (`ml/schema/uml_schema/models.py`, `size_for`): small ≤ 7, medium 8–14, large ≥ 15 classifier (lớp + enum) trong lời giải tham chiếu.
- Viết tiếng Việt vì người tham gia là sinh viên Việt Nam; dataset có cả `vi` và `en`, model sinh tên phần tử tiếng Anh nên đề yêu cầu cả hai điều kiện đặt tên tiếng Anh để kết quả so sánh được.
- **Không có trong dataset:** `check_novelty.py` quét mọi file JSON/JSONL trong `ml/data-pipeline` (mọi phiên bản dataset, candidate, pilot, run, review) và `ml/schema/samples`: 8 353 file, 788 văn bản yêu cầu khác nhau, 25 nhãn domain. Từ khoá domain của cả 3 đề (Anh + Việt) xuất hiện 0 lần; trùng trigram từ lớn nhất của một đề với một văn bản bất kỳ ≤ 0,050 (ngưỡng đạt < 0,10). Chạy thêm trên toàn bộ `ml/` (gồm eval, finetune): 8 614 file, 789 văn bản, vẫn đạt. Bản nháp T2 ban đầu có tiêm phòng; dataset có hệ thống tiêm chủng (người) nên đã đổi sang cấy chip định danh. Kết quả: [`novelty-check.md`](novelty-check.md).

Dataset nằm ngoài git, nên chạy lại kiểm tra trên máy có dữ liệu:

```bash
py docs/study/check_novelty.py --out docs/study/novelty-check.md      # exit 1 nếu có đề trùng
py docs/study/check_novelty.py --root ml                               # phạm vi rộng hơn
```

Sửa đề nào thì chạy lại lệnh trên và cập nhật `CHECKLIST_MAX` nếu số dòng checklist đổi.

## Thiết kế

- **Biến độc lập:** điều kiện `manual` (vẽ tay trên editor, không mở panel AI) và `ai` (dán đề vào **Sinh sơ đồ**, sau đó chỉnh tay và/hoặc **Nhờ AI sửa**).
- **Biến phụ thuộc:** thời gian hoàn thành (giây), thời gian thao tác = thời gian − thời gian chờ AI, điểm SUS; kèm chất lượng lúc báo xong (checklist %, số mục trong bảng **Vấn đề**).
- **Mỗi người làm cả 3 đề, mỗi đề một điều kiện** (làm một đề hai lần thì lần sau đã biết lời giải). Thứ tự đề cố định T1 → T2 → T3 (từ dễ đến khó); điều kiện xen kẽ theo nhóm:

| Nhóm | T1 | T2 | T3 | SUS sau T2 | SUS sau T3 |
|---|---|---|---|---|---|
| A (P01, P03, …) | manual | ai | manual | ai | manual |
| B (P02, P04, …) | ai | manual | ai | manual | ai |

  Ở mỗi đề và mỗi vị trí trong buổi, một nửa số người ở mỗi điều kiện, nên hiệu ứng quen tay / mệt được cân bằng giữa hai điều kiện. SUS của một điều kiện phát ngay sau đề cuối cùng của điều kiện đó; nhờ vậy cả hai nhóm đều điền SUS sau T2 và sau T3.
- Nhóm gán sẵn theo mã trong `data/participants.csv` (lẻ = A, chẵn = B). Nên tuyển số chẵn người (8 hoặc 10) để hai nhóm bằng nhau.

## Chuẩn bị (trước ngày thử nghiệm)

1. Chạy stack: trong `Web/`, `npm run stack:up`. Ghi lại commit (`git rev-parse --short HEAD`), model (`UML_MODEL_TAG` trong `Web/infra/.env`) và GPU/nơi chạy model vào phiếu bấm giờ — thời gian chờ AI phụ thuộc phần cứng.
2. Tăng hạn mức token ngày `AI_DAILY_TOKEN_QUOTA` trong `Web/infra/.env` (mặc định 200 000) đủ cho mọi lượt trong buổi rồi `npm run stack:up` lại; hết hạn mức giữa đề sẽ làm hỏng phép đo.
3. Tạo tài khoản tạm cho từng người (`p01@study.local`…) và 3 project trống `P01-T1`, `P01-T2`, `P01-T3` trong tài khoản đó. Không dùng chung tài khoản: lịch sử AI theo project là bằng chứng đối chiếu số lần gọi AI.
4. Gọi thử một lượt **Sinh sơ đồ** trước mỗi buổi để model đã nạp sẵn (lượt đầu sau khi khởi động chậm hơn hẳn).
5. Cùng một máy, một màn hình, chuột rời, trình duyệt zoom 100 % cho mọi người. In `consent.md`, `timing-sheet.md` và 2 bản `sus.md` cho mỗi người.
6. Chạy thử toàn bộ quy trình với một người không tính vào kết quả (pilot), sửa đề nếu có câu gây hiểu nhầm.

## Trong buổi (khoảng 2 giờ)

1. **Đồng ý** (5 phút): người tham gia đọc và ký `consent.md`; người điều phối gán mã, ghi thông tin người tham gia vào phiếu bấm giờ.
2. **Làm quen** (10 phút, không đo, **mọi người làm cả hai cách**):
   - Vẽ tay: 1 actor, 2 use case có quan hệ include; 2 lớp có thuộc tính, association có bội số; xem bảng **Vấn đề**.
   - AI: chọn **Ví dụ có sẵn** → ví dụ thư viện → **Sinh sơ đồ**; dùng **Nhờ AI sửa** đổi một chi tiết; thử **Hoàn tác lần AI**.
3. **Mỗi đề** (theo bảng nhóm, nghỉ 5 phút giữa các đề, không tính giờ):
   - Mở project `P__-T_`, mở file đề trên máy, nói rõ điều kiện. Nói "bắt đầu" → ghi `start`.
   - `manual`: không mở panel AI. `ai`: lượt AI đầu tiên phải là **Sinh sơ đồ** với **toàn bộ** phần "Yêu cầu" của đề, chọn cả Use case diagram và Class diagram, không dùng ví dụ có sẵn; sau đó được chỉnh tay, **Nhờ AI sửa**, sinh lại, hoàn tác tuỳ ý.
   - Mỗi lượt AI: bấm giờ từ lúc người tham gia bấm gửi đến lúc sơ đồ hiện ra; cộng dồn vào `ai_wait_s`, đếm `ai_calls`. Đối chiếu với **Lịch sử lượt AI** của project sau đề.
   - Người điều phối chỉ trả lời câu hỏi về giao diện ("nút X ở đâu"), không gợi ý cách mô hình hoá; ghi mọi câu hỏi vào ghi chú.
   - Người tham gia giơ tay báo xong → ghi `end`, `outcome = done`. Hết trần thời gian → dừng, `end` = lúc dừng, `outcome = timeout`. Xin bỏ cuộc → `gave_up`.
   - Ghi số trong **Vấn đề (n)** làm `lint_errors`; **Xuất → Cả dự án (.json)** và ảnh PNG từng sơ đồ, đặt tên `P__-T_`.
   - Nếu đây là đề cuối của một điều kiện (xem bảng nhóm): phát phiếu SUS cho điều kiện đó ngay.
4. **Kết thúc:** hỏi ngắn cảm nhận (không bắt buộc), cảm ơn.

## Sau buổi

1. Nhập `data/timing.csv` (mỗi người 3 dòng), `data/sus.csv` (mỗi người 2 dòng), điền `uml_experience` trong `data/participants.csv`. Giờ dạng `HH:MM:SS`; để trống `ai_wait_s` ở dòng `manual`.
2. Chấm `checklist_score` từ file JSON đã xuất theo [`facilitator-checklists.md`](facilitator-checklists.md); nên có người chấm thứ hai cho khoảng 20 % sơ đồ, không cho biết điều kiện.
3. Tính kết quả:

```bash
py docs/study/score_study.py                                                     # kiểm tra + in báo cáo
py docs/study/score_study.py --out docs/study/results.md --csv-dir docs/study/data/derived
py -m pytest -q docs/study                                                       # test của script
```

Script chỉ dùng thư viện chuẩn Python 3.11. Dữ liệu sai (giờ kết thúc trước giờ bắt đầu, `manual` có lượt AI, SUS ngoài 1–5, dòng trùng, checklist vượt số dòng, `done` quá trần hơn 1 phút…) → in từng lỗi kèm số dòng, exit 1. Lệch điều kiện so với bảng nhóm không phải lỗi nhưng được liệt kê trong báo cáo.

## Script tính gì

- **Thời gian** = `end − start` (gồm cả thời gian đọc đề ở cả hai điều kiện). `timeout`/`gave_up` tính bằng trần của đề và đếm ở cột "Không xong"; kiểm định hạng coi chúng là chậm nhất (đồng hạng).
- **Theo đề:** n, trung vị (Q1–Q3), TB ± SD, min–max của từng điều kiện; trung vị thời gian thao tác và chờ AI; trung vị checklist % và số vấn đề. So sánh hai điều kiện bằng **Mann–Whitney chính xác hai phía** (liệt kê mọi cách chia hạng, có hạng trung bình khi đồng hạng), tỉ số trung vị AI ÷ vẽ tay và **A** = P(lượt vẽ tay chậm hơn lượt AI) + ½ P(bằng).
- **Trong từng người:** mỗi lượt chia cho trung vị thời gian của đề đó, lấy trung bình theo người × điều kiện, so cặp bằng **Wilcoxon dấu-hạng chính xác**. Phần này dùng được cả n nhỏ vì mỗi người tự làm đối chứng cho mình.
- **SUS** (Brooke 1996): câu lẻ x − 1, câu chẵn 5 − x, tổng × 2,5 → 0–100. Báo TB ± SD, trung vị, số phiếu ≥ 68 (trung bình các nghiên cứu đã công bố); hiệu cặp AI − vẽ tay bằng Wilcoxon chính xác.
- `--csv-dir` ghi `attempts.csv` và `sus.csv` đã tính (giây, điểm) để vẽ biểu đồ cho luận văn.

## Hạn chế cần ghi trong luận văn

- n nhỏ (8–10), mỗi đề chỉ có 4–5 người mỗi điều kiện: kiểm định theo đề có lực thấp; nên nhấn mạnh độ lớn hiệu và khoảng hơn là p.
- Thứ tự đề cố định; điều kiện được cân bằng theo vị trí nhưng không cân bằng thứ tự đề.
- Bản dịch SUS tiếng Việt chưa được kiểm định.
- Thời gian chờ AI phụ thuộc GPU và nơi chạy model — luôn báo kèm thời gian thao tác và cấu hình máy.
- Người điều phối đồng thời là tác giả hệ thống; checklist do tác giả chấm → dùng người chấm thứ hai không biết điều kiện để giảm thiên lệch.
- Người tham gia là sinh viên, không phải người làm phân tích thiết kế chuyên nghiệp.

## Bảo mật dữ liệu

`data/` chỉ chứa mã người tham gia. Bảng tên ↔ mã, phiếu đồng ý có chữ ký và bản ghi màn hình (nếu có) giữ ngoài repo. File sơ đồ đã xuất không chứa tên người tham gia, nhưng tài khoản tạm không được đặt theo tên thật.

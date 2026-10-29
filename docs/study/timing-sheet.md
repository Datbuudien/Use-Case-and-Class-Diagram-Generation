# Phiếu bấm giờ (người điều phối)

In một phiếu cho mỗi người tham gia. Giờ ghi theo **một đồng hồ duy nhất** (đồng hồ máy người điều phối), định dạng `HH:MM:SS`.

**Mã:** `P__` · **Nhóm:** ☐ A ☐ B · **Ngày:** ____ / ____ / ______ · **Người điều phối:** ____________

**Phiên bản ứng dụng (commit):** ________ · **Model AI:** ______________________ · **GPU / nơi chạy model:** ______________

## Thông tin người tham gia

- Năm học / ngành: ______________________
- Kinh nghiệm UML tự đánh giá (1 = chưa từng vẽ, 3 = đã vẽ trong môn học, 5 = dùng thường xuyên): ☐ 1 ☐ 2 ☐ 3 ☐ 4 ☐ 5
- Công cụ UML đã dùng: ______________________ · Đã dùng công cụ AI sinh mã/sơ đồ: ☐ Chưa ☐ Thỉnh thoảng ☐ Thường xuyên

## Điều kiện theo nhóm

| Nhóm | T1 (≤ 15 phút) | T2 (≤ 30 phút) | T3 (≤ 45 phút) | SUS sau T2 | SUS sau T3 |
|---|---|---|---|---|---|
| A | Vẽ tay | AI + chỉnh | Vẽ tay | AI + chỉnh | Vẽ tay |
| B | AI + chỉnh | Vẽ tay | AI + chỉnh | Vẽ tay | AI + chỉnh |

## Từng đề

| | T1 | T2 | T3 |
|---|---|---|---|
| Project | `P__-T1` | `P__-T2` | `P__-T3` |
| Điều kiện (`manual` / `ai`) | | | |
| **start** — lúc nói "bắt đầu" | | | |
| Lần AI 1: bấm gửi → sơ đồ hiện (giây) | | | |
| Lần AI 2 (giây) | | | |
| Lần AI 3 (giây) | | | |
| **ai_wait_s** — tổng các lần AI | | | |
| **ai_calls** — số lần gửi AI (sinh + sửa) | | | |
| **end** — lúc giơ tay báo xong / hết giờ | | | |
| **outcome** (`done` / `timeout` / `gave_up`) | | | |
| **lint_errors** — số trong "Vấn đề (n)" lúc kết thúc | | | |
| Đã xuất "Cả dự án (.json)" + PNG từng sơ đồ | ☐ | ☐ | ☐ |
| Ghi chú (sự cố, hỏi gì, lệch quy trình) | | | |

`checklist_score` chấm sau buổi theo `facilitator-checklists.md`, không ghi ở đây.

## Sau buổi

- ☐ Phiếu đồng ý đã ký, cất riêng (không scan vào repo).
- ☐ 2 phiếu SUS đã thu, đủ 10 câu.
- ☐ Đối chiếu `ai_calls` với trang lịch sử AI của từng project (project vẽ tay phải không có job nào).
- ☐ Nhập `data/timing.csv` (3 dòng) và `data/sus.csv` (2 dòng); điền `uml_experience` trong `data/participants.csv`.
- ☐ Chạy `py docs/study/score_study.py` để kiểm tra dữ liệu nhập không lỗi.

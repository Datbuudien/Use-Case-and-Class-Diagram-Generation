# Phiếu khảo sát mức độ dễ sử dụng (SUS)

**Mã người tham gia:** `P__` · **Điều kiện:** ☐ Vẽ tay ☐ AI + chỉnh · **Sau đề:** ☐ T2 ☐ T3

"Hệ thống" trong phiếu này là **cách làm bạn vừa dùng** ở điều kiện đã đánh dấu (vẽ tay trên editor, hoặc sinh bằng AI rồi chỉnh), không phải cách làm còn lại.

Khoanh **một** số cho mỗi câu: 1 = Hoàn toàn không đồng ý … 5 = Hoàn toàn đồng ý. Trả lời theo cảm nhận đầu tiên, đừng suy nghĩ quá lâu. Nếu không chắc, chọn 3. Hãy trả lời **đủ 10 câu**.

| # | Câu hỏi | 1 | 2 | 3 | 4 | 5 |
|---|---|:-:|:-:|:-:|:-:|:-:|
| 1 | Tôi nghĩ rằng tôi muốn sử dụng hệ thống này thường xuyên. | ☐ | ☐ | ☐ | ☐ | ☐ |
| 2 | Tôi thấy hệ thống phức tạp một cách không cần thiết. | ☐ | ☐ | ☐ | ☐ | ☐ |
| 3 | Tôi thấy hệ thống dễ sử dụng. | ☐ | ☐ | ☐ | ☐ | ☐ |
| 4 | Tôi nghĩ rằng tôi cần người am hiểu kỹ thuật hỗ trợ thì mới dùng được hệ thống này. | ☐ | ☐ | ☐ | ☐ | ☐ |
| 5 | Tôi thấy các chức năng của hệ thống được kết hợp với nhau tốt. | ☐ | ☐ | ☐ | ☐ | ☐ |
| 6 | Tôi thấy hệ thống có quá nhiều điểm thiếu nhất quán. | ☐ | ☐ | ☐ | ☐ | ☐ |
| 7 | Tôi nghĩ rằng hầu hết mọi người sẽ học cách dùng hệ thống này rất nhanh. | ☐ | ☐ | ☐ | ☐ | ☐ |
| 8 | Tôi thấy hệ thống rất rườm rà, khó thao tác. | ☐ | ☐ | ☐ | ☐ | ☐ |
| 9 | Tôi cảm thấy rất tự tin khi sử dụng hệ thống. | ☐ | ☐ | ☐ | ☐ | ☐ |
| 10 | Tôi phải học nhiều thứ trước khi có thể bắt đầu dùng hệ thống này. | ☐ | ☐ | ☐ | ☐ | ☐ |

Góp ý thêm (không bắt buộc):

&nbsp;

&nbsp;

---

## Ghi chú cho người điều phối (không in trang này)

- Bản gốc: J. Brooke, "SUS: A 'quick and dirty' usability scale", 1996 — dùng tự do, chỉ cần trích nguồn. Bản tiếng Việt trên là bản dịch của nhóm, **chưa được kiểm định**; ghi điều này ở phần hạn chế của luận văn.
- Giữ nguyên thứ tự và chiều câu (câu lẻ tích cực, câu chẵn tiêu cực); không đổi thang điểm.
- Nhập vào `data/sus.csv` đúng số đã khoanh (1–5) ở `q1`…`q10`, `condition` là `manual` hoặc `ai`. Câu bỏ trống: hỏi lại người tham gia ngay khi thu phiếu; nếu họ không trả lời, ghi 3 theo hướng dẫn gốc của SUS và ghi chú trong `timing.csv` (cột `notes`).
- Điểm SUS do `score_study.py` tính (câu lẻ: x − 1, câu chẵn: 5 − x, tổng × 2,5), không tính tay.

Bản gốc tiếng Anh để đối chiếu:

1. I think that I would like to use this system frequently.
2. I found the system unnecessarily complex.
3. I thought the system was easy to use.
4. I think that I would need the support of a technical person to be able to use this system.
5. I found the various functions in this system were well integrated.
6. I thought there was too much inconsistency in this system.
7. I would imagine that most people would learn to use this system very quickly.
8. I found the system very cumbersome to use.
9. I felt very confident using the system.
10. I needed to learn a lot of things before I could get going with this system.

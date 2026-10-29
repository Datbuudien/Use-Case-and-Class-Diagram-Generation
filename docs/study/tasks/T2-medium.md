# Đề T2 — Trạm cứu hộ và nhận nuôi thú cưng (vừa)

**Thời gian tối đa:** 30 phút · **Kết quả cần nộp:** 1 sơ đồ Use Case + 1 sơ đồ lớp trong project người điều phối đã mở sẵn.

Cách làm (vẽ tay hay dùng AI rồi chỉnh) do người điều phối thông báo trước khi bắt đầu.

- Đặt tên phần tử bằng tiếng Anh (lớp `PascalCase`, thuộc tính `camelCase`, use case là cụm động từ).
- Cần có: actor, use case, quan hệ include/extend nếu đề nêu; lớp, enum, thuộc tính (có kiểu), quan hệ giữa các lớp (có bội số).
- Không bắt buộc phương thức và ràng buộc (constraint).
- Xong khi bạn thấy hai sơ đồ đã thể hiện đủ yêu cầu bên dưới: giơ tay báo người điều phối. Cố gắng để bảng **Vấn đề** của editor không còn mục nào.

## Yêu cầu

<!-- requirements:start -->
Trạm cứu hộ chó mèo Bình An cần hệ thống quản lý việc tiếp nhận thú cứu hộ và cho nhận nuôi.

1. Mọi người dùng có tài khoản với họ tên, email và số điện thoại. Có ba loại người dùng: người nhận nuôi (ghi thêm địa chỉ và nhà có sân hay không), nhân viên trạm (ghi thêm mã nhân viên) và bác sĩ thú y (ghi thêm số chứng chỉ hành nghề).
2. Nhân viên trạm tiếp nhận thú được cứu hộ, ghi tên gọi, loài, năm sinh ước tính, ngày tiếp nhận và trạng thái (đang chăm sóc, sẵn sàng nhận nuôi, đã giữ chỗ, đã được nhận nuôi). Việc tiếp nhận luôn bao gồm xếp thú vào một chuồng. Mỗi chuồng có mã chuồng và sức chứa; số thú trong một chuồng không được vượt sức chứa.
3. Bác sĩ thú y khám sức khoẻ cho thú. Mỗi lần khám ghi ngày khám, cân nặng (kg), nhận xét và kết luận thú có đủ sức khoẻ để được nhận nuôi hay không. Nếu thú chưa có chip định danh, trong lần khám đó bác sĩ cấy chip và ghi số chip cùng ngày cấy; mỗi con có nhiều nhất một chip.
4. Người nhận nuôi xem danh sách thú đang sẵn sàng nhận nuôi và gửi đơn nhận nuôi cho một con. Đơn ghi thời điểm gửi và trạng thái (đã gửi, đã hẹn thăm nhà, đã duyệt, bị từ chối). Mỗi người nhận nuôi có tối đa hai đơn chưa xử lý xong cùng lúc.
5. Nhân viên trạm hẹn lịch thăm nhà cho một đơn và sau buổi thăm ghi nhận xét cùng kết quả đạt hay không đạt. Mỗi đơn có nhiều nhất một buổi thăm nhà.
6. Nhân viên trạm chỉ duyệt đơn khi buổi thăm nhà đạt và lần khám gần nhất của thú kết luận đủ sức khoẻ; nếu không, đơn bị từ chối. Khi đơn được duyệt, thú chuyển sang trạng thái đã giữ chỗ.
7. Với đơn đã duyệt, nhân viên trạm lập hợp đồng nhận nuôi ghi ngày ký và phí nhận nuôi. Ký hợp đồng luôn bao gồm việc người nhận nuôi thanh toán phí qua cổng thanh toán trực tuyến bên ngoài. Khi hợp đồng được ký, thú chuyển sang trạng thái đã được nhận nuôi.
<!-- requirements:end -->

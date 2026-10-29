# Đề T1 — Vườn rau cộng đồng (nhỏ)

**Thời gian tối đa:** 15 phút · **Kết quả cần nộp:** 1 sơ đồ Use Case + 1 sơ đồ lớp trong project người điều phối đã mở sẵn.

Cách làm (vẽ tay hay dùng AI rồi chỉnh) do người điều phối thông báo trước khi bắt đầu.

- Đặt tên phần tử bằng tiếng Anh (lớp `PascalCase`, thuộc tính `camelCase`, use case là cụm động từ).
- Cần có: actor, use case, quan hệ include/extend nếu đề nêu; lớp, enum, thuộc tính (có kiểu), quan hệ giữa các lớp (có bội số).
- Không bắt buộc phương thức và ràng buộc (constraint).
- Xong khi bạn thấy hai sơ đồ đã thể hiện đủ yêu cầu bên dưới: giơ tay báo người điều phối. Cố gắng để bảng **Vấn đề** của editor không còn mục nào.

## Yêu cầu

<!-- requirements:start -->
Ban quản lý vườn rau cộng đồng của một khu chung cư cần hệ thống cho cư dân thuê luống trồng theo mùa vụ. Cư dân đăng ký làm thành viên với họ tên, số điện thoại và số căn hộ. Vườn được chia thành nhiều luống; mỗi luống có mã luống, diện tích tính bằng mét vuông và cho biết luống có vòi tưới riêng hay không. Người quản lý vườn thêm luống mới và có thể tạm khoá một luống đang cải tạo. Mỗi mùa vụ có tên, ngày bắt đầu và ngày kết thúc; người quản lý tạo mùa vụ trước khi nhận đơn. Thành viên gửi đơn thuê một luống cụ thể cho một mùa vụ; đơn ghi thời điểm gửi và trạng thái chờ duyệt, đã duyệt hoặc bị từ chối. Người quản lý xét từng đơn: trước khi duyệt, hệ thống luôn kiểm tra luống không bị khoá và chưa được giao cho thành viên khác trong cùng mùa vụ. Trong một mùa vụ, mỗi luống chỉ được giao cho nhiều nhất một thành viên. Thành viên có đơn đã duyệt ghi nhật ký chăm sóc cho luống của mình; mỗi mục nhật ký có ngày, loại công việc (gieo hạt, tưới nước, bón phân hoặc thu hoạch) và ghi chú. Với mục thu hoạch, thành viên nhập thêm sản lượng tính bằng kilôgam.
<!-- requirements:end -->

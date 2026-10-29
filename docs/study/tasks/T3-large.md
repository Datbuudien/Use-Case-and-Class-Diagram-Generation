# Đề T3 — Ngân hàng thực phẩm từ thiện (lớn)

**Thời gian tối đa:** 45 phút · **Kết quả cần nộp:** 1 sơ đồ Use Case + 1 sơ đồ lớp trong project người điều phối đã mở sẵn.

Cách làm (vẽ tay hay dùng AI rồi chỉnh) do người điều phối thông báo trước khi bắt đầu.

- Đặt tên phần tử bằng tiếng Anh (lớp `PascalCase`, thuộc tính `camelCase`, use case là cụm động từ).
- Cần có: actor, use case, quan hệ include/extend nếu đề nêu; lớp, enum, thuộc tính (có kiểu), quan hệ giữa các lớp (có bội số).
- Không bắt buộc phương thức và ràng buộc (constraint).
- Xong khi bạn thấy hai sơ đồ đã thể hiện đủ yêu cầu bên dưới: giơ tay báo người điều phối. Cố gắng để bảng **Vấn đề** của editor không còn mục nào.

## Yêu cầu

<!-- requirements:start -->
Ngân hàng thực phẩm Chia Sẻ nhận thực phẩm quyên góp, lưu kho và phân phối cho các tổ chức từ thiện đối tác như bếp ăn và mái ấm. Mọi người dùng có tài khoản với họ tên, email, số điện thoại và thời điểm tạo tài khoản; điều phối viên kho chỉ cần tài khoản để đăng nhập.

- Là nhà hảo tâm, tôi muốn đăng ký một lần quyên góp gồm nhiều dòng hàng, mỗi dòng ghi mặt hàng, số lượng và hạn sử dụng, để kho biết trước hàng sẽ đến. Nhà hảo tâm là cá nhân hoặc doanh nghiệp; doanh nghiệp ghi thêm mã số thuế. Lần quyên góp ghi thời điểm đăng ký và trạng thái đã đăng ký, đã nhận hoặc bị từ chối.
- Là nhà hảo tâm, tôi muốn xem lịch sử các lần quyên góp của mình.
- Là điều phối viên kho, tôi muốn tiếp nhận hàng quyên góp khi xe đến. Việc tiếp nhận luôn bao gồm kiểm tra hạn sử dụng: dòng hàng còn dưới 7 ngày sử dụng bị loại. Mỗi dòng được chấp nhận trở thành một lô tồn kho có mã lô, số lượng còn lại và hạn sử dụng, đặt trong một khu lưu trữ. Nếu nhà hảo tâm là doanh nghiệp, tôi cấp thêm biên nhận quyên góp có số biên nhận và ngày cấp để họ khấu trừ thuế.
- Là điều phối viên kho, tôi muốn quản lý danh mục mặt hàng (tên, đơn vị tính, kiểu bảo quản yêu cầu) và các khu lưu trữ (mã khu, kiểu bảo quản khô, mát hoặc đông lạnh, sức chứa tính bằng kg). Một lô chỉ được đặt vào khu có cùng kiểu bảo quản với mặt hàng của lô.
- Là đại diện của một tổ chức đối tác, tôi muốn gửi yêu cầu phân phối gồm nhiều dòng, mỗi dòng ghi mặt hàng và số lượng cần, kèm ngày cần nhận. Mỗi tổ chức đối tác có tên, địa chỉ, số giấy phép hoạt động và cho biết đã được xác minh hay chưa; một tổ chức có nhiều đại diện, mỗi đại diện ghi thêm chức vụ. Yêu cầu ghi thời điểm gửi và trạng thái đã gửi, đã duyệt, đã giao hoặc đã huỷ; tôi có thể huỷ yêu cầu khi nó chưa được duyệt.
- Là điều phối viên kho, tôi muốn xác minh tổ chức đối tác mới, vì chỉ yêu cầu của tổ chức đã xác minh mới được duyệt.
- Là điều phối viên kho, tôi muốn duyệt yêu cầu phân phối. Việc duyệt luôn bao gồm phân bổ lô hàng: mỗi dòng yêu cầu được gán một lô tồn kho cùng mặt hàng, ưu tiên lô có hạn sử dụng sớm nhất, và số lượng còn lại của lô bị trừ tương ứng.
- Là điều phối viên kho, tôi muốn tạo chuyến giao cho một yêu cầu đã duyệt, ghi thời điểm xuất kho và biển số xe.
- Là đại diện tổ chức đối tác, tôi muốn xác nhận đã nhận hàng; khi đó chuyến giao ghi thời điểm nhận và yêu cầu chuyển sang trạng thái đã giao.
- Là điều phối viên kho, tôi muốn tạo ca tình nguyện (ngày, giờ bắt đầu, giờ kết thúc, công việc, số người tối đa) và điểm danh những người đã đến ca.
- Là tình nguyện viên, tôi muốn đăng ký hoặc huỷ đăng ký một ca còn chỗ. Tình nguyện viên ghi thêm số điện thoại liên hệ khẩn cấp. Hệ thống gửi tin nhắn nhắc ca cho người đã đăng ký trước 24 giờ qua dịch vụ SMS bên ngoài.
<!-- requirements:end -->

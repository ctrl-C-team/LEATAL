# PHÂN CÔNG NHIỆM VỤ — LEATAL

**Đề tài:** Xây dựng website hỗ trợ thực hành giao tiếp tiếng Anh trực tuyến (Ứng dụng Leatal).

**Công nghệ:** Python (Flask/Django mô hình MVC), PostgreSQL, WebRTC, HTML/CSS/JavaScript.

**Căn cứ:** Mục 4 của `Nhóm CTRL C báo cáo giữa kì.pdf`. Phân công triển khai đề xuất cho giai đoạn lập trình và tích hợp hệ thống.

## 1. Bảng tổng hợp phân công nhiệm vụ

| STT | Thành viên | Mô đun phụ trách |
|---|---|---|
| 1 | **Nguyễn Xuân Lợi** | Quản lý tài khoản và hồ sơ: `TK-01-01`, `TK-01-02`, `TK-01-03`, `TK-01-04`, `TK-02-01`, `TK-02-02`, `TK-02-03`, `TK-03-01`, `TK-03-02`, `TK-03-03`, `TK-03-04`, `TK-03-05`, `TK-04-01`, `TK-04-02`, `TK-05-01`, `TK-05-02`, `TK-06-01`<br>Quản lý quyền truy cập của Admin: `PQ-00-01`, `PQ-01-01`, `PQ-01-02`, `PQ-02-01`, `PQ-03-01`, `PQ-03-02`, `PQ-04-01`, `PQ-04-02`, `PQ-04-03`, `PQ-04-04` |
| 2 | **Nguyễn Tấn Tài** | Kết nối người học: `KN-01-01`, `KN-01-02`, `KN-02-01`, `KN-02-02`, `KN-02-03`, `KN-03-01`, `KN-03-02`, `KN-03-03`, `KN-04-01`, `KN-04-02`, `KN-05-01` |
| 3 | **Nguyễn Lê Hữu Chinh** | Tổ chức kết nối trực tuyến: `TT-01-01`, `TT-01-02`, `TT-01-03`, `TT-01-04`, `TT-02-01`, `TT-02-02`, `TT-03-01`, `TT-03-02`, `TT-03-03`<br>Thống kê hoạt động hệ thống: `TKE-01-01`, `TKE-02-01`, `TKE-02-02`, `TKE-03-01`, `TKE-04-01` |
| 4 | **Bùi Trọng Tuấn Tài** | Bảo vệ và hỗ trợ người dùng: `BV-01-01`, `BV-01-02`, `BV-02-01`, `BV-03-01`, `BV-04-01`, `BV-05-01`<br>Kiểm duyệt báo cáo vi phạm: `KD-01-01`, `KD-02-01`, `KD-03-01`, `KD-04-01`, `KD-04-02`, `KD-05-01`, `KD-06-01`, `KD-07-01`<br>Tiếp nhận, xử lý yêu cầu hỗ trợ: `HT-01-01`, `HT-02-01`, `HT-03-01`, `HT-04-01` |

**Đối chiếu:** 70/70 mã mô đun thuộc 8 phân hệ, mỗi mã có đúng một người phụ trách.

## 2. Mô tả chi tiết nhiệm vụ từng thành viên

### 2.1. Nguyễn Xuân Lợi

**Vai trò:** Trưởng nhóm — Kiến trúc lõi (Core), Tài khoản và Quản trị phân quyền.

**Nhánh tính năng:** `feature/loi-core-auth-admin`.

#### Quản lý tài khoản và hồ sơ — `modules/account/`

| Mã | Tên mô đun theo báo cáo |
|---|---|
| TK-01-01 | Đăng ký tài khoản bằng Email |
| TK-01-02 | Xác minh tài khoản qua Email (OTP/Link) |
| TK-01-03 | Đăng ký / Liên kết và Đăng nhập nhanh qua Google OAuth2 |
| TK-01-04 | Xác nhận Điều khoản sử dụng, Chính sách quyền riêng tư và Quy tắc cộng đồng |
| TK-02-01 | Cập nhật và kiểm tra thông tin hồ sơ bắt buộc |
| TK-02-02 | Chọn chủ đề quan tâm (Interests) |
| TK-02-03 | Cập nhật ảnh đại diện, giới thiệu & khu vực |
| TK-03-01 | Đăng nhập bằng Email/Mật khẩu & Kiểm tra trạng thái phiên truy cập |
| TK-03-02 | Đăng xuất tài khoản |
| TK-03-03 | Quên mật khẩu và Đặt lại mật khẩu mới |
| TK-03-04 | Đổi mật khẩu khi đang đăng nhập |
| TK-03-05 | Đổi email đăng nhập và quản lý liên kết Google |
| TK-04-01 | Cấu hình quyền hiển thị hồ sơ (Privacy) |
| TK-04-02 | Chuyển đổi ngôn ngữ giao diện (Vi/En) |
| TK-05-01 | Gửi yêu cầu xóa tài khoản (Chờ xóa 90 ngày) |
| TK-05-02 | Hủy yêu cầu xóa & Khôi phục tài khoản |
| TK-06-01 | Xem lịch sử các phiên luyện tập gần nhất |

Xây dựng trọn bộ luồng đăng ký đủ 18 tuổi, xác minh OTP, liên kết Google OAuth2, quản lý phiên đăng nhập duy nhất, hoàn thiện hồ sơ, quyền riêng tư, chuyển đổi ngôn ngữ, cơ chế chờ xóa 90 ngày và tra cứu lịch sử luyện tập.

#### Quản lý quyền truy cập của Admin — `modules/admin_rbac/`

| Mã | Tên mô đun theo báo cáo |
|---|---|
| PQ-00-01 | Đăng nhập cổng Quản trị (Admin Portal), kích hoạt tài khoản và đổi mật khẩu |
| PQ-01-01 | Tra cứu danh sách tài khoản Admin & Xem phạm vi quyền hiện tại |
| PQ-01-02 | Tạo mới tài khoản Admin & Khóa / Mở khóa tài khoản Admin |
| PQ-02-01 | Xem ma trận phân hệ & Cập nhật phân quyền cho Admin (Gán / Sửa / Thu hồi) |
| PQ-03-01 | Tra cứu nhật ký thay đổi quyền (Audit Log) & Gửi thông báo biến động quyền |
| PQ-03-02 | Tra cứu nhật ký truy cập dữ liệu nhạy cảm và nhật ký thay đổi cấu hình |
| PQ-04-01 | Quản lý danh mục luyện tập và câu hỏi mở đầu |
| PQ-04-02 | Quản lý danh mục lý do báo cáo và từ khóa cấm |
| PQ-04-03 | Quản lý tham số hệ thống |
| PQ-04-04 | Quản lý phiên bản Điều khoản, Chính sách quyền riêng tư và Quy tắc cộng đồng |

Xây dựng cổng quản trị tách biệt, cơ chế RBAC cho 4 vai trò vận hành (Super Admin, Kiểm duyệt viên, Phân tích viên, Nhân viên hỗ trợ), nhật ký kiểm toán bất biến và quản trị toàn bộ danh mục/tham số hệ thống.

**Nhiệm vụ bổ sung:** Khởi tạo cấu trúc Python MVC, kết nối PostgreSQL (`core/database.py`), lớp cha `BaseModel`, middleware phân quyền, layout dùng chung (`base_user.html`, `base_admin.html`). Quản lý nhánh `develop`, review PR và tích hợp toàn hệ thống.

**Sản phẩm bàn giao:** Khung dự án `core/`, script khởi tạo 47 bảng PostgreSQL, Model, Controller, Route, Template và kiểm thử cho 2 phân hệ được giao qua Pull Request.

**Tiêu chí nghiệm thu:** Đảm bảo ràng buộc đủ 18 tuổi, một phiên đăng nhập hoạt động, phân quyền Admin chặt chẽ và bảo toàn dữ liệu khi ẩn danh mục đang dùng.

### 2.2. Nguyễn Tấn Tài

**Vai trò:** Kết nối người học, thuật toán ghép cặp và nhắn tin bạn bè.

**Nhánh tính năng:** `feature/tantai-matching-social`.

#### Kết nối người học — `modules/matching_social/`

| Mã | Tên mô đun theo báo cáo |
|---|---|
| KN-01-01 | Thiết lập tiêu chí ưu tiên tìm đối tác (Matching Filters) |
| KN-01-02 | Kiểm tra & Chuẩn bị Camera, Microphone trước khi tìm |
| KN-02-01 | Bắt đầu tìm kiếm & Hủy yêu cầu tìm đối tác |
| KN-02-02 | Đề xuất mở rộng tiêu chí khi chờ quá 60 giây |
| KN-02-03 | Lọc loại trừ, Tính điểm tương thích & Tự động vào cuộc gọi |
| KN-03-01 | Gửi lời mời kết bạn |
| KN-03-02 | Quản lý lời mời kết bạn (Chấp nhận / Từ chối / Thu hồi) |
| KN-03-03 | Xem danh sách bạn bè & Hủy kết bạn (Unfriend) |
| KN-04-01 | Gửi & nhận tin nhắn văn bản, emoji, hình ảnh với bạn bè |
| KN-04-02 | Đồng bộ trạng thái tin nhắn (Đã gửi/Đã xem) & Tải lịch sử phân trang |
| KN-05-01 | Tìm kiếm người học theo tên hoặc mã và xem hồ sơ |

Xây dựng bộ lọc tiêu chí tìm kiếm, giao diện kiểm tra thiết bị trước khi gọi, hàng chờ ghép cặp (Matching Queue) có đếm giờ và đề xuất nới rộng tiêu chí sau 60 giây. Triển khai thuật toán chấm điểm ưu tiên 2 chiều (Chủ đề → Trình độ → Mục tiêu → Nhóm tuổi → Khu vực), lọc loại trừ tài khoản bị chặn hoặc vừa Next trong 30 phút. Xây dựng hệ thống kết bạn, tìm kiếm người học và khung chat bạn bè thời gian thực.

**Nhiệm vụ bổ sung:** Phối hợp với Hữu Chinh thống nhất cấu trúc khởi tạo `session_id` (bảng `PHIÊN LUYỆN TẬP`) khi ghép cặp thành công để điều hướng tự động vào phòng gọi.

**Sản phẩm bàn giao:** Model, Controller, Service ghép cặp, Route, Template và kiểm thử cho phân hệ `matching_social` qua Pull Request.

**Tiêu chí nghiệm thu:** Không ghép cặp bị chặn/vừa Next; tin nhắn chỉ gửi được khi còn là bạn bè và không bị chặn; trạng thái trực tuyến tuân thủ cấu hình quyền riêng tư.

### 2.3. Nguyễn Lê Hữu Chinh

**Vai trò:** Tổ chức kết nối trực tuyến (WebRTC) và Thống kê hoạt động hệ thống.

**Nhánh tính năng:** `feature/chinh-call-analytics`.

#### Tổ chức kết nối trực tuyến — `modules/live_call/`

| Mã | Tên mô đun theo báo cáo |
|---|---|
| TT-01-01 | Truyền phát Video/Audio thời gian thực & Theo dõi thời lượng gọi |
| TT-01-02 | Hiển thị hồ sơ đối tác & Gợi ý câu hỏi mở đầu theo Chủ đề chung (Ice-breaker) |
| TT-01-03 | Chuyển đối tác nhanh (Next), Thẻ hậu cuộc gọi và tự động tìm mới khi đối tác rời |
| TT-01-04 | Tự động kết nối lại (Auto-Reconnect) khi rớt mạng tạm thời |
| TT-02-01 | Khởi tạo cuộc gọi trực tiếp cho bạn bè (Hỗ trợ Hủy & Tự ngắt sau 30s) |
| TT-02-02 | Nhận cuộc gọi đến từ bạn bè (Trả lời hoặc Từ chối) |
| TT-03-01 | Bật/Tắt Camera, Microphone & Chọn hiệu ứng nền/bộ lọc |
| TT-03-02 | Chia sẻ màn hình (Screen Sharing) & Dừng chia sẻ |
| TT-03-03 | Nhắn tin tạm thời trong phiên gọi và Kết thúc cuộc gọi |

Xây dựng phòng gọi video thời gian thực bằng WebRTC/WebSocket, hiển thị câu hỏi mở đầu, cơ chế Next kèm thẻ hậu cuộc gọi 60 giây, tự động kết nối lại trong 15 giây khi mất mạng. Triển khai luồng gọi trực tiếp bạn bè (đổ chuông tối đa 30 giây, không có nút Next), chia sẻ màn hình và bộ đệm chat tạm tối đa 50 tin lưu 72 giờ phục vụ báo cáo.

#### Thống kê hoạt động hệ thống — `modules/analytics/`

| Mã | Tên mô đun theo báo cáo |
|---|---|
| TKE-01-01 | Thống kê quy mô tăng trưởng & Cơ cấu nhân khẩu học người dùng |
| TKE-02-01 | Thống kê hiệu suất ghép cặp & Thời lượng phiên luyện tập |
| TKE-02-02 | Thống kê hành vi trong cuộc gọi (Next, Kết thúc, Mất mạng) & Mức độ dùng tính năng |
| TKE-03-01 | Thống kê tỷ lệ ngừng hoạt động theo kỳ (Churn Rate) & Tài khoản bỏ lâu ngày |
| TKE-04-01 | Thống kê yêu cầu xóa tài khoản, Lý do xóa, Tỷ lệ khôi phục trong 90 ngày & Xóa hoàn tất |

Xây dựng các truy vấn tổng hợp (đếm, tổng, trung bình) từ PostgreSQL và trực quan hóa biểu đồ cho Phân tích viên & Super Admin, đảm bảo không để lộ nội dung riêng tư của người dùng.

**Nhiệm vụ bổ sung:** Ghi nhận chính xác các mốc thời gian (`Thời điểm kết nối`, `Thời điểm kết thúc`) và sự kiện thống kê (`SỰ KIỆN THỐNG KÊ`) để phục vụ tính toán thời lượng phiên hợp lệ ($\ge 10$ giây).

**Sản phẩm bàn giao:** Signaling Server/WebRTC client, Model, Controller, Template phòng gọi & Dashboard biểu đồ thống kê qua Pull Request.

**Tiêu chí nghiệm thu:** Hai trình duyệt kết nối được âm thanh/hình ảnh; gọi nhỡ không tính thời lượng; số liệu thống kê khớp dữ liệu trong PostgreSQL.

### 2.4. Bùi Trọng Tuấn Tài

**Vai trò:** Bảo vệ người dùng, Kiểm duyệt vi phạm và Tiếp nhận xử lý hỗ trợ.

**Nhánh tính năng:** `feature/tuantai-safety-mod`.

#### Bảo vệ và hỗ trợ người dùng — `modules/safety_support/`

| Mã | Tên mô đun theo báo cáo |
|---|---|
| BV-01-01 | Gửi báo cáo vi phạm (trong cuộc gọi, Thẻ hậu cuộc gọi, Lịch sử hoặc chat bạn bè) |
| BV-01-02 | Theo dõi danh sách và trạng thái xử lý báo cáo đã gửi |
| BV-02-01 | Chặn người dùng (Block: Tự động Next nếu đang gọi ghép) & Quản lý bỏ chặn |
| BV-03-01 | Xem thông báo, Đánh dấu đã đọc/Xóa & Cấu hình bật/tắt nhóm thông báo |
| BV-04-01 | Gửi yêu cầu hỗ trợ kỹ thuật hoặc Khiếu nại khóa tài khoản & Phản hồi hội thoại |
| BV-05-01 | Tra cứu hướng dẫn sử dụng và Câu hỏi thường gặp |

Xây dựng luồng gửi báo cáo (không ngắt cuộc gọi, tự trích xuất bằng chứng kèm mã băm SHA-256), quản lý chặn 2 chiều, trung tâm thông báo thời gian thực (nhóm an toàn tài khoản luôn bật), cổng gửi phiếu hỗ trợ/khiếu nại và trang tra cứu FAQ.

#### Kiểm duyệt báo cáo vi phạm — `modules/moderation/`

| Mã | Tên mô đun theo báo cáo |
|---|---|
| KD-01-01 | Giám sát tiếp nhận báo cáo và hạn chế ghép tạm thời |
| KD-02-01 | Xem hàng chờ báo cáo và nhận xử lý trong 24 giờ |
| KD-03-01 | Kiểm tra chi tiết báo cáo: bằng chứng hệ thống, tiền sử chế tài và độ tin cậy |
| KD-04-01 | Ghi nhận kết luận kiểm duyệt và áp dụng chế tài (Bác bỏ / Cảnh cáo / Tạm khóa / Khóa vĩnh viễn) |
| KD-04-02 | Mở khóa tài khoản thủ công hoặc Tự động mở khóa khi hết hạn tạm khóa |
| KD-05-01 | Xem xét & Phán quyết khiếu nại về xử lý vi phạm (Appeal Review) |
| KD-06-01 | Tra cứu nhật ký kiểm duyệt (Audit Log bất biến) |
| KD-07-01 | Xem thống kê báo cáo vi phạm, Tỷ lệ xử lý tự động, Tái phạm & Khiếu nại |

Xây dựng hàng chờ kiểm duyệt 24 giờ, cơ chế khóa vĩnh viễn cần 2 kiểm duyệt viên xác nhận, quy trình xét khiếu nại độc lập (người xét khác người phạt) và nhật ký kiểm duyệt bất biến.

#### Tiếp nhận, xử lý yêu cầu hỗ trợ — `modules/support_desk/`

| Mã | Tên mô đun theo báo cáo |
|---|---|
| HT-01-01 | Tra cứu danh sách, Xem chi tiết phiếu hỗ trợ & Nhận thông báo phản hồi mới |
| HT-02-01 | Gửi phản hồi hỗ trợ, Cập nhật trạng thái, Chuyển tiếp nhầm mục sang Kiểm duyệt & Đóng phiếu |
| HT-03-01 | Tra cứu lịch sử và thống kê xử lý hỗ trợ |
| HT-04-01 | Quản lý danh mục Hướng dẫn và Câu hỏi thường gặp (Thêm / Sửa / Ẩn-Hiện) |

Xây dựng hàng chờ phiếu hỗ trợ cho Nhân viên hỗ trợ, luồng chuyển tiếp khiếu nại chế tài sang Kiểm duyệt viên (không tự thay đổi chế tài) và quản trị nội dung bài viết FAQ.

**Nhiệm vụ bổ sung:** Cung cấp các hàm dịch vụ dùng chung (`is_blocked`, `get_active_sanction`, `push_notification`) để các phân hệ khác gọi kiểm tra.

**Sản phẩm bàn giao:** Model, Controller, Service, Template và kịch bản kiểm thử nghiệp vụ an toàn/kiểm duyệt qua Pull Request.

**Tiêu chí nghiệm thu:** Chặn đúng đối tác đang gọi thì ngắt phiên ngay; nhân viên hỗ trợ không thể tự gỡ khóa tài khoản; nhật ký kiểm duyệt không thể sửa/xóa.

## 3. Quy định phối hợp và tích hợp

Toàn nhóm phát triển trên một repository Python chung, mỗi người cài đặt PostgreSQL local riêng và dùng chung script tạo 47 bảng từ `docs/database_schema.sql`. Không tạo 4 dự án độc lập.

Luồng nghiệm thu chung: đăng ký & xác minh → hoàn thiện hồ sơ → thiết lập tiêu chí → tìm & ghép cặp → gọi WebRTC & Ice-breaker → kết bạn & nhắn tin → báo cáo/chặn → kiểm duyệt & khiếu nại → thống kê hệ thống.

- Mỗi người chỉ sửa code trong thư mục `modules/` của mình; thay đổi trong `core/` hoặc `templates/base_*.html` phải trao đổi với Trưởng nhóm (Nguyễn Xuân Lợi).
- Tạo nhánh tính năng từ `develop`, commit theo chuẩn `[Mã-Module] Mô tả`, push lên GitHub bằng VSCode và mở Pull Request vào `develop`. Tuyệt đối không push trực tiếp lên `main`.
- Không commit file `.env`, thông tin kết nối PostgreSQL cá nhân, thư mục `venv/` hoặc ảnh/tệp tải lên thực tế.

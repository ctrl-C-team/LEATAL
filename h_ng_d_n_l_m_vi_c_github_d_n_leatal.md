# HƯỚNG DẪN LÀM VIỆC VỚI GIT & GITHUB – DỰ ÁN LEATAL

Tài liệu này quy định quy trình làm việc nhóm trên kho lưu trữ `ctrl-C-team/LEATAL` nhằm hạn chế xung đột mã nguồn (conflict) và dễ dàng kiểm soát tiến độ theo từng phân hệ.

---

## 1. Quy tắc bắt buộc
* **Tuyệt đối không** viết code hoặc `git push` trực tiếp lên nhánh chính (`main`).
* Mỗi thành viên chỉ làm việc trên nhánh (`branch`) thuộc phân hệ được phân công.
* Mọi thay đổi muốn đưa vào nhánh `main` đều phải thông qua **Pull Request (PR)** và được Trưởng nhóm kiểm tra (review).
* Luôn đặt nội dung commit gắn với **Mã Module** trong báo cáo (ví dụ: `TK-01-01`, `KN-02-03`, `TT-01-01`...).

---

## 2. Phân công phân hệ và tên nhánh (Branches)

| Thành viên | Phân hệ phụ trách | Tên nhánh Git |
| :--- | :--- | :--- |
| **Nguyễn Xuân Lợi** *(Trưởng nhóm)* | **MOD-01:** Tài khoản & Hồ sơ<br>**MOD-05:** Quản lý quyền Admin | `feature/mod01-account`<br>`feature/mod05-admin-auth` |
| **Bùi Trọng Tuấn Tài** | **MOD-02:** Kết nối người học<br>**MOD-07:** Thống kê hệ thống | `feature/mod02-matching`<br>`feature/mod07-analytics` |
| **Lê Hữu Tài Chinh** | **MOD-03:** Kết nối trực tuyến (WebRTC)<br>**MOD-04:** Bảo vệ & Hỗ trợ người dùng | `feature/mod03-webrtc-call`<br>`feature/mod04-safety` |
| **Nguyễn Tấn Tài** | **MOD-06:** Kiểm duyệt báo cáo vi phạm<br>**MOD-08:** Tiếp nhận & Xử lý hỗ trợ | `feature/mod06-moderation`<br>`feature/mod08-support` |

---

## 3. Thiết lập lần đầu trên máy cá nhân

### Bước 1: Chấp nhận lời mời cộng tác
Truy cập trang GitHub của dự án (`https://github.com/ctrl-C-team/LEATAL`) và bấm **Accept invitation** (Chấp nhận lời mời) để có quyền đẩy code.

### Bước 2: Cấu hình thông tin Git (nếu chưa cài)
Mở Terminal / Command Prompt (CMD) và chạy:
```cmd
git config --global user.name "TenCuaBan"
git config --global user.email "email_github_cua_ban@gmail.com"
```

### Bước 3: Kéo dự án về máy
```cmd
git clone https://github.com/ctrl-C-team/LEATAL.git
cd LEATAL
```

### Bước 4: Tạo và chuyển sang nhánh riêng của bạn
Ví dụ dành cho **Tuấn Tài** (các bạn khác thay bằng tên nhánh tương ứng ở bảng mục 2):
```cmd
git checkout -b feature/mod02-matching
git push -u origin feature/mod02-matching
```

---

## 4. Quy trình làm việc hằng ngày

### Bước 1: Cập nhật code mới nhất trước khi code
Trước khi bắt đầu viết code mới, hãy đồng bộ code mới nhất từ nhánh `main` về nhánh của bạn để tránh xung đột:
```cmd
git checkout main
git pull origin main
git checkout <ten-nhanh-cua-ban>
git merge main
```

### Bước 2: Lưu và đẩy code lên GitHub
Mỗi khi hoàn thành một chức năng nhỏ hoặc kết thúc buổi làm việc:
```cmd
git add .
git commit -m "[Ma-Module] Mo ta ngan gon chuc nang vua lam"
git push
```
*Ví dụ commit chuẩn:*
* `git commit -m "[TK-01-01] Hoan thanh giao dien va kiem tra tuoi dang ky"`
* `git commit -m "[TT-01-03] Them nut Next va the hau cuoc goi 60s"`

---

## 5. Quy trình gộp code (Pull Request)

Khi đã hoàn thành một tính năng hoàn chỉnh và chạy thử không có lỗi:
1. Đảm bảo đã `git push` toàn bộ thay đổi mới nhất lên nhánh của bạn.
2. Truy cập kho lưu trữ `ctrl-C-team/LEATAL` trên GitHub → Chọn tab **Pull requests (Yêu cầu kéo)**.
3. Bấm **New pull request**:
   * **base:** chọn `main`
   * **compare:** chọn nhánh `feature/...` của bạn.
4. Đặt tiêu đề PR theo cú pháp: `[Ma-Module] Ten tinh nang`.
5. Trong phần mô tả, ghi ngắn gọn các phần đã làm (nếu có gắn với Issue thì thêm dòng `Closes #<so-issue>`).
6. Bấm **Create pull request** và nhắn vào nhóm chat để Trưởng nhóm kiểm tra và duyệt (Merge).
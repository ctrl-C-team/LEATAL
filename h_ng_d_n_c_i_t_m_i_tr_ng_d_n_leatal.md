# HƯỚNG DẪN CÀI ĐẶT MÔI TRƯỜNG PHÁT TRIỂN — DỰ ÁN LEATAL

Tài liệu này giúp cả 4 thành viên đồng bộ môi trường lập trình **Python + PostgreSQL + WebRTC** trên máy cá nhân (Windows) để tránh lỗi *"máy mình chạy được, máy bạn bị lỗi"*.

---

## 1. Công cụ cần cài đặt trước
Mỗi thành viên cần cài đặt đúng phiên bản tối thiểu sau:
* **Python:** `3.11` trở lên (khi cài nhớ tích chọn **Add Python to PATH**).
* **PostgreSQL:** `16` trở lên (cài kèm **pgAdmin 4** để quản lý CSDL).
* **Git** và **Visual Studio Code (VS Code)**.

Kiểm tra nhanh trong Command Prompt (CMD):
```cmd
python --version
psql --version
git --version
```

---

## 2. Thiết lập môi trường ảo Python (`venv`)
Mở Terminal tại thư mục gốc `LEATAL` và chạy lần lượt các lệnh sau:

### Bước 1: Tạo môi trường ảo
```cmd
python -m venv venv
```

### Bước 2: Kích hoạt môi trường ảo
* **Trên Command Prompt (CMD):**
  ```cmd
  venv\Scripts\activate
  ```
* **Trên PowerShell (VS Code Terminal):**
  ```powershell
  .\venv\Scripts\Activate.ps1
  ```
*(Khi thấy chữ `(venv)` xuất hiện ở đầu dòng lệnh là kích hoạt thành công.)*

### Bước 3: Cài đặt toàn bộ thư viện dùng chung
```cmd
pip install --upgrade pip
pip install -r requirements.txt
```

---

## 3. Thiết lập cơ sở dữ liệu PostgreSQL
1. Mở **pgAdmin 4**, đăng nhập bằng mật khẩu user `postgres` bạn đã đặt khi cài đặt.
2. Chuột phải vào **Databases** → **Create** → **Database...**
3. Đặt tên chính xác là: `leatal_db` → bấm **Save**.
4. Mở **Query Tool** trên `leatal_db` và chạy file script `docs/database_schema.sql` (do Trưởng nhóm cung cấp) để tạo đủ 47 bảng.

---

## 4. Tạo file cấu hình biến môi trường (`.env`)
Tại thư mục gốc `LEATAL`, mỗi thành viên tự tạo một file tên là `.env` và dán nội dung mẫu sau (sửa lại mật khẩu PostgreSQL và email của bạn):

```env
# Cấu hình ứng dụng Flask
FLASK_APP=app.py
FLASK_ENV=development
SECRET_KEY=leatal-dev-secret-key-thay-doi-khi-deploy

# Kết nối PostgreSQL local (sửa mat_khau_cua_ban)
DATABASE_URL=postgresql://postgres:mat_khau_cua_ban@localhost:5432/leatal_db

# Cấu hình gửi Email OTP (TK-01-02, TK-03-03)
MAIL_SERVER=smtp.gmail.com
MAIL_PORT=587
MAIL_USE_TLS=True
MAIL_USERNAME=your_email@gmail.com
MAIL_PASSWORD=your_app_password

# Cấu hình Google OAuth2 (TK-01-03)
GOOGLE_CLIENT_ID=your_google_client_id
GOOGLE_CLIENT_SECRET=your_google_client_secret
```

---

## 5. File `.gitignore` bắt buộc (Tránh đẩy file rác lên GitHub)
Tạo file `.gitignore` ở thư mục gốc `LEATAL` với nội dung sau trước khi commit:

```gitignore
# Môi trường ảo Python
venv/
__pycache__/
*.py[cod]

# Biến môi trường & mật khẩu cá nhân
.env

# Tệp tải lên thực tế của người dùng
uploads/
static/uploads/

# File cấu hình riêng của IDE
.vscode/
.idea/
.DS_Store
```

---

## 6. Kiểm tra đồng bộ
Sau khi cài đặt xong, chạy lệnh sau để kiểm tra kết nối thư viện không bị lỗi:
```cmd
python -c "import flask, psycopg2, flask_socketio; print('Moi truong Leatal san sang!')"
```
Nếu màn hình in ra `Moi truong Leatal san sang!` là bạn đã hoàn tất cài đặt.
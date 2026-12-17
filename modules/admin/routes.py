import hashlib
from datetime import datetime, timedelta
from functools import wraps
from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from werkzeug.security import generate_password_hash, check_password_hash
from core.database import get_db

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


def ensure_admin_schema(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS quan_tri_vien (
            ma_qtv INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL UNIQUE,
            ten_hien_thi TEXT NOT NULL,
            mat_khau_da_bam TEXT NOT NULL,
            vai_tro TEXT DEFAULT 'Moderator',
            so_lan_sai INTEGER DEFAULT 0,
            khoa_den TEXT,
            trang_thai TEXT DEFAULT 'Hoạt động',
            ngay_tao TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS nhat_ky_kiem_toan (
            ma_nhat_ky INTEGER PRIMARY KEY AUTOINCREMENT,
            ma_qtv INTEGER,
            email_thuc_hien TEXT,
            hanh_dong TEXT NOT NULL,
            chi_tiet TEXT,
            ip_address TEXT,
            thoi_diem TEXT NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS hang_cho_vi_pham (
            ma_ho_so TEXT PRIMARY KEY,
            nguon_phat_sinh TEXT NOT NULL,
            ma_nguoi_bi_bao_cao INTEGER,
            ten_doi_tuong TEXT NOT NULL,
            trinh_do TEXT DEFAULT 'B1',
            tien_su TEXT DEFAULT 'Chưa có',
            ly_do TEXT NOT NULL,
            so_bao_cao_gop INTEGER DEFAULT 1,
            han_sla_phut INTEGER DEFAULT 60,
            trang_thai TEXT DEFAULT 'Chờ xử lý',
            so_mod_dong_thuan INTEGER DEFAULT 0,
            sha256_bang_chung TEXT,
            ghi_chu_xu_ly TEXT,
            ngay_tao TEXT
        )
    """)

    # Tạo tài khoản quản trị mặc định
    if not conn.execute("SELECT 1 FROM quan_tri_vien LIMIT 1").fetchone():
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn.execute("""
            INSERT INTO quan_tri_vien (email, ten_hien_thi, mat_khau_da_bam, vai_tro, ngay_tao)
            VALUES (?, ?, ?, 'Super Admin', ?)
        """, ("admin@leatal.vn", "Minh Anh (Admin)", generate_password_hash("Admin@123"), now_str))
        conn.execute("""
            INSERT INTO quan_tri_vien (email, ten_hien_thi, mat_khau_da_bam, vai_tro, ngay_tao)
            VALUES (?, ?, ?, 'Moderator', ?)
        """, ("mod@leatal.vn", "Thu Hà (Moderator)", generate_password_hash("Mod@123"), now_str))

    # Dữ liệu mẫu hàng chờ báo cáo vi phạm khớp nghiệp vụ MOD-06
    if not conn.execute("SELECT 1 FROM hang_cho_vi_pham LIMIT 1").fetchone():
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        samples = [
            ("#RP-1042", "Cuộc gọi 1-1", None, "Trần Minh Quân", "B1", "1 lần cảnh cáo",
             "Hành vi không phù hợp", 2, 18, "Chờ xử lý", 0,
             hashlib.sha256(b"RP-1042-EVIDENCE").hexdigest(), ""),
            ("#RP-1039", "Cuộc gọi 1-1", None, "Phạm Văn Đức", "A2", "2 lần tạm khóa",
             "Quấy rối nghiêm trọng", 1, 42, "Chờ Mod thứ 2", 1,
             hashlib.sha256(b"RP-1039-EVIDENCE").hexdigest(), "Mod #1 đề xuất khóa vĩnh viễn"),
            ("#RP-1035", "Tin nhắn", None, "Lê Hoàng Anh", "A2", "Chưa có",
             "Tin nhắn quảng cáo (Spam)", 1, 120, "Chờ xử lý", 0,
             hashlib.sha256(b"RP-1035-EVIDENCE").hexdigest(), ""),
            ("#RP-1028", "Cuộc gọi 1-1", None, "Nguyễn Quốc Bảo", "B2", "Chưa có",
             "Ngôn từ thiếu chuẩn mực", 1, 300, "Chờ xử lý", 0,
             hashlib.sha256(b"RP-1028-EVIDENCE").hexdigest(), "")
        ]
        conn.executemany("""
            INSERT INTO hang_cho_vi_pham (
                ma_ho_so, nguon_phat_sinh, ma_nguoi_bi_bao_cao, ten_doi_tuong, trinh_do,
                tien_su, ly_do, so_bao_cao_gop, han_sla_phut, trang_thai, so_mod_dong_thuan,
                sha256_bang_chung, ghi_chu_xu_ly, ngay_tao
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [s + (now_str,) for s in samples])

    conn.commit()


def write_audit_log(conn, qtv_id, email_str, action, detail=""):
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ip_addr = request.headers.get("X-Forwarded-For", request.remote_addr or "127.0.0.1")
    conn.execute("""
        INSERT INTO nhat_ky_kiem_toan (ma_qtv, email_thuc_hien, hanh_dong, chi_tiet, ip_address, thoi_diem)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (qtv_id, email_str, action, detail, ip_addr, now_str))


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        admin_id = session.get("admin_id")
        if not admin_id:
            return redirect(url_for("admin.login"))

        last_active_str = session.get("admin_last_active")
        now_dt = datetime.now()
        remaining_seconds = 30 * 60
        if last_active_str:
            last_dt = datetime.strptime(last_active_str, "%Y-%m-%d %H:%M:%S")
            elapsed = (now_dt - last_dt).total_seconds()
            if elapsed > 30 * 60:
                conn = get_db()
                ensure_admin_schema(conn)
                write_audit_log(conn, admin_id, session.get("admin_email", ""), "Tự động đăng xuất", "Hết thời gian chờ 30 phút")
                conn.commit()
                conn.close()
                for k in ("admin_id", "admin_email", "admin_name", "admin_role", "admin_last_active"):
                    session.pop(k, None)
                flash("Phiên làm việc quản trị đã tự động đăng xuất sau 30 phút không thao tác.", "info")
                return redirect(url_for("admin.login"))
            remaining_seconds = max(60, int(30 * 60 - elapsed))

        session["admin_last_active"] = now_dt.strftime("%Y-%m-%d %H:%M:%S")
        request.admin_remaining_sec = remaining_seconds
        return f(*args, **kwargs)
    return decorated


@admin_bp.route("/login", methods=["GET", "POST"])
def login():
    if session.get("admin_id"):
        return redirect(url_for("admin.dashboard"))

    conn = get_db()
    ensure_admin_schema(conn)

    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        remember_device = bool(request.form.get("remember_device"))
        now_dt = datetime.now()
        now_str = now_dt.strftime("%Y-%m-%d %H:%M:%S")

        qtv = conn.execute("SELECT * FROM quan_tri_vien WHERE LOWER(email) = ?", (email,)).fetchone()
        if not qtv:
            write_audit_log(conn, None, email, "Đăng nhập thất bại", "Email quản trị không tồn tại")
            conn.commit()
            conn.close()
            flash("Email hoặc mật khẩu quản trị không chính xác.", "danger")
            return render_template("admin/login.html", email=email)

        if qtv["trang_thai"] != "Hoạt động":
            conn.close()
            flash("Tài khoản quản trị này đã bị vô hiệu hóa.", "danger")
            return render_template("admin/login.html", email=email)

        if qtv["khoa_den"]:
            lock_until = datetime.strptime(qtv["khoa_den"], "%Y-%m-%d %H:%M:%S")
            if now_dt < lock_until:
                mins_left = max(1, int((lock_until - now_dt).total_seconds() // 60) + 1)
                conn.close()
                flash(f"Tài khoản đang tạm khóa do nhập sai 5 lần. Vui lòng thử lại sau {mins_left} phút.", "danger")
                return render_template("admin/login.html", email=email)
            conn.execute("UPDATE quan_tri_vien SET so_lan_sai = 0, khoa_den = NULL WHERE ma_qtv = ?", (qtv["ma_qtv"],))
            conn.commit()

        if not check_password_hash(qtv["mat_khau_da_bam"], password):
            new_fails = (qtv["so_lan_sai"] or 0) + 1
            if new_fails >= 5:
                lock_str = (now_dt + timedelta(minutes=15)).strftime("%Y-%m-%d %H:%M:%S")
                conn.execute("UPDATE quan_tri_vien SET so_lan_sai = ?, khoa_den = ? WHERE ma_qtv = ?", (new_fails, lock_str, qtv["ma_qtv"]))
                write_audit_log(conn, qtv["ma_qtv"], email, "Khóa tạm thời 15 phút", "Nhập sai mật khẩu quá 5 lần")
                conn.commit()
                conn.close()
                flash("Bạn đã nhập sai mật khẩu 5 lần. Tài khoản bị khóa trong 15 phút.", "danger")
            else:
                conn.execute("UPDATE quan_tri_vien SET so_lan_sai = ? WHERE ma_qtv = ?", (new_fails, qtv["ma_qtv"]))
                write_audit_log(conn, qtv["ma_qtv"], email, "Đăng nhập thất bại", f"Sai mật khẩu lần {new_fails}/5")
                conn.commit()
                conn.close()
                flash(f"Mật khẩu không chính xác (còn {5 - new_fails} lần thử).", "danger")
            return render_template("admin/login.html", email=email)

        conn.execute("UPDATE quan_tri_vien SET so_lan_sai = 0, khoa_den = NULL WHERE ma_qtv = ?", (qtv["ma_qtv"],))
        write_audit_log(conn, qtv["ma_qtv"], qtv["email"], "Đăng nhập Cổng Quản trị", f"Vai trò: {qtv['vai_tro']}")
        conn.commit()
        conn.close()

        session["admin_id"] = qtv["ma_qtv"]
        session["admin_email"] = qtv["email"]
        session["admin_name"] = qtv["ten_hien_thi"]
        session["admin_role"] = qtv["vai_tro"]
        session["admin_last_active"] = now_str
        session.permanent = remember_device
        return redirect(url_for("admin.dashboard"))

    conn.close()
    return render_template("admin/login.html", email="")


@admin_bp.route("/logout")
def logout():
    if session.get("admin_id"):
        conn = get_db()
        ensure_admin_schema(conn)
        write_audit_log(conn, session.get("admin_id"), session.get("admin_email", ""), "Đăng xuất chủ động", "Kết thúc phiên quản trị")
        conn.commit()
        conn.close()
    for k in ("admin_id", "admin_email", "admin_name", "admin_role", "admin_last_active"):
        session.pop(k, None)
    return redirect(url_for("admin.login"))


@admin_bp.route("/")
@admin_bp.route("/dashboard")
@admin_required
def dashboard():
    tab = request.args.get("tab", "queue")
    flt = request.args.get("filter", "all")
    q = (request.args.get("q") or "").strip().lower()

    conn = get_db()
    ensure_admin_schema(conn)

    # Đồng bộ thêm các báo cáo mới từ bảng bao_cao_vi_pham (nếu người dùng mới gửi từ web)
    try:
        user_reports = conn.execute("""
            SELECT bc.ma_bao_cao, bc.ly_do_chinh, bc.mo_ta_chi_tiet, bc.trang_thai, bc.ngay_tao,
                   u.ma_nguoi_dung, u.ten_hien_thi, u.ma_trinh_do
            FROM bao_cao_vi_pham bc
            LEFT JOIN nguoi_dung u ON u.ma_nguoi_dung = bc.ma_nguoi_bi_bao_cao
            ORDER BY bc.ma_bao_cao DESC LIMIT 20
        """).fetchall()
        for r in user_reports:
            code_id = f"#RP-{1042 + int(r['ma_bao_cao'])}"
            if not conn.execute("SELECT 1 FROM hang_cho_vi_pham WHERE ma_ho_so = ?", (code_id,)).fetchone():
                ev_hash = hashlib.sha256(f"{code_id}-{r['mo_ta_chi_tiet']}".encode()).hexdigest()
                conn.execute("""
                    INSERT INTO hang_cho_vi_pham (
                        ma_ho_so, nguon_phat_sinh, ma_nguoi_bi_bao_cao, ten_doi_tuong, trinh_do,
                        tien_su, ly_do, so_bao_cao_gop, han_sla_phut, trang_thai, so_mod_dong_thuan,
                        sha256_bang_chung, ghi_chu_xu_ly, ngay_tao
                    ) VALUES (?, 'Cuộc gọi 1-1', ?, ?, ?, 'Chưa có', ?, 1, 55, 'Chờ xử lý', 0, ?, '', ?)
                """, (
                    code_id, r["ma_nguoi_dung"], r["ten_hien_thi"] or "Người dùng LEATAL",
                    r["ma_trinh_do"] or "B1", r["ly_do_chinh"] or "Vi phạm quy tắc cộng đồng",
                    ev_hash, r["ngay_tao"] or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                ))
        conn.commit()
    except Exception:
        conn.rollback()

    all_reports = conn.execute("""
        SELECT * FROM hang_cho_vi_pham
        WHERE trang_thai != 'Đã xử lý'
        ORDER BY han_sla_phut ASC
    """).fetchall()

    # Áp dụng bộ lọc & tìm kiếm
    reports = []
    for item in all_reports:
        if flt == "urgent" and (item["han_sla_phut"] or 0) > 60:
            continue
        if flt == "consensus" and item["trang_thai"] != "Chờ Mod thứ 2":
            continue
        if flt == "call" and item["nguon_phat_sinh"] != "Cuộc gọi 1-1":
            continue
        if q and (q not in item["ma_ho_so"].lower() and q not in item["ten_doi_tuong"].lower() and q not in item["ly_do"].lower()):
            continue
        reports.append(item)

    pending_count = len(all_reports)
    urgent_count = sum(1 for x in all_reports if (x["han_sla_phut"] or 0) <= 60)
    consensus_count = sum(1 for x in all_reports if x["trang_thai"] == "Chờ Mod thứ 2")
    call_count = sum(1 for x in all_reports if x["nguon_phat_sinh"] == "Cuộc gọi 1-1")

    users_count = conn.execute("SELECT COUNT(*) FROM nguoi_dung").fetchone()[0]
    sessions_count = conn.execute("SELECT COUNT(*) FROM phien_luyen_tap").fetchone()[0]
    topics = conn.execute("SELECT * FROM chu_de").fetchall()
    levels = conn.execute("SELECT * FROM trinh_do ORDER BY thu_tu").fetchall()
    logs = conn.execute("SELECT * FROM nhat_ky_kiem_toan ORDER BY ma_nhat_ky DESC LIMIT 25").fetchall()

    tickets = []
    try:
        tickets = conn.execute("SELECT * FROM yeu_cau_ho_tro ORDER BY ma_yeu_cau DESC LIMIT 20").fetchall()
    except Exception:
        pass

    conn.close()
    return render_template(
        "admin/dashboard.html",
        tab=tab,
        flt=flt,
        q=q,
        reports=reports,
        pending_count=pending_count,
        urgent_count=urgent_count,
        consensus_count=consensus_count,
        call_count=call_count,
        users_count=users_count,
        sessions_count=sessions_count,
        topics=topics,
        levels=levels,
        logs=logs,
        tickets=tickets,
        remaining_sec=getattr(request, "admin_remaining_sec", 27 * 60 + 15)
    )


@admin_bp.route("/report/action", methods=["POST"])
@admin_required
def report_action():
    ma_ho_so = (request.form.get("ma_ho_so") or "").strip()
    decision = request.form.get("decision", "warn")
    note = (request.form.get("note") or "").strip()

    conn = get_db()
    ensure_admin_schema(conn)
    row = conn.execute("SELECT * FROM hang_cho_vi_pham WHERE ma_ho_so = ?", (ma_ho_so,)).fetchone()

    if row:
        if decision == "ban_permanent":
            if row["trang_thai"] == "Chờ Mod thứ 2":
                conn.execute("""
                    UPDATE hang_cho_vi_pham
                    SET trang_thai = 'Đã xử lý', so_mod_dong_thuan = 2, ghi_chu_xu_ly = ?
                    WHERE ma_ho_so = ?
                """, (note or "Đã khóa vĩnh viễn sau đồng thuận 2 Mod", ma_ho_so))
                if row["ma_nguoi_bi_bao_cao"]:
                    conn.execute("UPDATE nguoi_dung SET trang_thai_tai_khoan = 'Bị khóa' WHERE ma_nguoi_dung = ?", (row["ma_nguoi_bi_bao_cao"],))
                write_audit_log(conn, session.get("admin_id"), session.get("admin_email"), "Đồng thuận khóa vĩnh viễn", f"Hồ sơ {ma_ho_so} ({row['ten_doi_tuong']})")
                flash(f"Đã xác nhận đồng thuận Mod thứ 2 và khóa vĩnh viễn đối tượng trong hồ sơ {ma_ho_so}.", "success")
            else:
                conn.execute("""
                    UPDATE hang_cho_vi_pham
                    SET trang_thai = 'Chờ Mod thứ 2', so_mod_dong_thuan = 1, ghi_chu_xu_ly = ?
                    WHERE ma_ho_so = ?
                """, (note or "Đề xuất khóa vĩnh viễn - Chờ Mod thứ 2 phê duyệt", ma_ho_so))
                write_audit_log(conn, session.get("admin_id"), session.get("admin_email"), "Đề xuất khóa vĩnh viễn", f"Hồ sơ {ma_ho_so} chuyển sang chờ Mod thứ 2")
                flash(f"Đã ghi nhận đề xuất khóa vĩnh viễn cho {ma_ho_so}. Hồ sơ chuyển sang trạng thái 'Chờ Mod thứ 2'.", "info")
        else:
            label_map = {
                "warn": "Gửi cảnh cáo vi phạm",
                "temp_ban": "Tạm khóa tài khoản 7 ngày",
                "dismiss": "Bác bỏ báo cáo (Không vi phạm)"
            }
            action_label = label_map.get(decision, "Đã xử lý")
            conn.execute("""
                UPDATE hang_cho_vi_pham
                SET trang_thai = 'Đã xử lý', ghi_chu_xu_ly = ?
                WHERE ma_ho_so = ?
            """, (note or action_label, ma_ho_so))
            write_audit_log(conn, session.get("admin_id"), session.get("admin_email"), action_label, f"Hồ sơ {ma_ho_so} ({row['ten_doi_tuong']})")
            flash(f"Đã xử lý hồ sơ {ma_ho_so}: {action_label}.", "success")

        conn.commit()
    conn.close()
    return redirect(url_for("admin.dashboard"))
import modules.admin.home_content_routes  # noqa: E402,F401

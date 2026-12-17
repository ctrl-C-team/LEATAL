import csv
import hashlib
import io
from datetime import datetime, timedelta
from functools import wraps
from flask import Blueprint, Response, flash, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from core.database import get_db
from core.home_content_service import _is_pg, count_by_status, ensure_home_content_schema
from core.image_utils import image_file_to_data_url

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")

ADMIN_ROLES = ("Super Admin", "Moderator", "Data Analyst", "Supporter")

# Phân quyền theo vai trò: "manage" (xem + thêm/sửa/duyệt/xóa), "view" (chỉ xem), "none"
ROLE_PERMISSIONS = {
    "Super Admin": {
        "accounts": "manage",
        "catalog": "manage",
        "audit": "view",
        "queue": "manage",
        "home_content": "manage",
        "appeals": "manage",
        "stats": "manage",
        "kb": "manage",
    },
    "Moderator": {
        "accounts": "view",
        "catalog": "view",
        "audit": "view",
        "queue": "manage",
        "home_content": "manage",
        "appeals": "manage",
        "stats": "view",
        "kb": "view",
    },
    "Data Analyst": {
        "accounts": "view",
        "catalog": "view",
        "audit": "view",
        "queue": "view",
        "home_content": "view",
        "appeals": "view",
        "stats": "manage",
        "kb": "view",
    },
    "Supporter": {
        "accounts": "view",
        "catalog": "view",
        "audit": "view",
        "queue": "view",
        "home_content": "view",
        "appeals": "view",
        "stats": "view",
        "kb": "manage",
    },
}

DEFAULT_TAB_BY_ROLE = {
    "Super Admin": "accounts",
    "Moderator": "queue",
    "Data Analyst": "stats",
    "Supporter": "kb",
}

BREADCRUMB_MAP = {
    "accounts": ("Quản trị hệ thống", "Tài khoản & Phân quyền"),
    "catalog": ("Quản trị hệ thống", "Danh mục & Cấu hình"),
    "audit": ("Quản trị hệ thống", "Nhật ký kiểm toán"),
    "queue": ("Kiểm duyệt vi phạm", "Hàng chờ xử lý"),
    "auto": ("Kiểm duyệt vi phạm", "Giám sát tự động"),
    "home_content": ("Kiểm duyệt vi phạm", "Nội dung Trang chủ"),
    "appeals": ("Kiểm duyệt vi phạm", "Xử lý khiếu nại"),
    "stats": ("Thống kê hệ thống", "Tổng quan số liệu"),
    "kb": ("Hỗ trợ & Tri thức", "Hàng chờ phiếu hỗ trợ"),
    "profile": ("Tài khoản quản trị", "Cài đặt thông tin cá nhân"),
}

SESSION_KEYS = (
    "admin_id",
    "admin_email",
    "admin_name",
    "admin_role",
    "admin_avatar",
    "admin_last_active",
)


def _table_columns(conn, table_name):
    if _is_pg(conn):
        rows = conn.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = ?",
            (table_name,),
        ).fetchall()
        return {r[0] for r in rows}
    rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {r[1] for r in rows}


def get_admin_permission(role, feature):
    perms = ROLE_PERMISSIONS.get(role) or ROLE_PERMISSIONS["Moderator"]
    return perms.get(feature, "view")


def can_manage(feature, role=None):
    target_role = role or session.get("admin_role", "Moderator")
    return get_admin_permission(target_role, feature) == "manage"


def role_default_tab(role):
    return DEFAULT_TAB_BY_ROLE.get(role, "queue")


def ensure_admin_schema(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS quan_tri_vien (
            ma_qtv INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL UNIQUE,
            ten_hien_thi TEXT NOT NULL,
            mat_khau_da_bam TEXT NOT NULL,
            vai_tro TEXT DEFAULT 'Moderator',
            anh_dai_dien TEXT DEFAULT '',
            so_dien_thoai TEXT DEFAULT '',
            ghi_chu_noi_bo TEXT DEFAULT '',
            notif_seen_at TEXT DEFAULT '',
            so_lan_sai INTEGER DEFAULT 0,
            khoa_den TEXT,
            trang_thai TEXT DEFAULT 'Hoạt động',
            ngay_tao TEXT
        )
    """)

    qtv_cols = _table_columns(conn, "quan_tri_vien")
    for col_name, col_def in (
        ("anh_dai_dien", "TEXT DEFAULT ''"),
        ("so_dien_thoai", "TEXT DEFAULT ''"),
        ("ghi_chu_noi_bo", "TEXT DEFAULT ''"),
        ("notif_seen_at", "TEXT DEFAULT ''"),
    ):
        if col_name not in qtv_cols:
            conn.execute(f"ALTER TABLE quan_tri_vien ADD COLUMN {col_name} {col_def}")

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

    conn.execute("""
        CREATE TABLE IF NOT EXISTS khieu_nai_quan_tri (
            ma_khieu_nai INTEGER PRIMARY KEY AUTOINCREMENT,
            ma_hien_thi TEXT NOT NULL UNIQUE,
            ten_nguoi_gui TEXT NOT NULL,
            email_nguoi_gui TEXT DEFAULT '',
            loai_khieu_nai TEXT NOT NULL,
            noi_dung TEXT NOT NULL,
            trang_thai TEXT NOT NULL DEFAULT 'Chờ xử lý',
            phan_hoi TEXT DEFAULT '',
            nguoi_xu_ly TEXT DEFAULT '',
            ngay_tao TEXT NOT NULL
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS phieu_ho_tro (
            ma_phieu INTEGER PRIMARY KEY AUTOINCREMENT,
            ma_hien_thi TEXT NOT NULL,
            ma_nguoi_gui INTEGER NOT NULL,
            danh_muc TEXT NOT NULL,
            tieu_de TEXT NOT NULL,
            noi_dung TEXT NOT NULL,
            trang_thai TEXT NOT NULL DEFAULT 'Đang xử lý',
            phan_hoi_ky_thuat TEXT,
            ngay_gui TEXT NOT NULL
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS bai_tri_thuc (
            ma_bai INTEGER PRIMARY KEY AUTOINCREMENT,
            tieu_de TEXT NOT NULL,
            danh_muc TEXT NOT NULL DEFAULT 'Hướng dẫn',
            noi_dung TEXT NOT NULL,
            trang_thai TEXT NOT NULL DEFAULT 'Đang hiển thị',
            nguoi_tao TEXT DEFAULT '',
            ngay_cap_nhat TEXT NOT NULL
        )
    """)

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    default_admins = [
        ("admin@leatal.vn", "Minh Anh (Admin)", "Admin@123", "Super Admin"),
        ("mod@leatal.vn", "Thu Hà (Moderator)", "Mod@123", "Moderator"),
        ("analyst@leatal.vn", "Hoàng Nam (Analyst)", "Analyst@123", "Data Analyst"),
        ("supporter@leatal.vn", "Lan Phương (Supporter)", "Supporter@123", "Supporter"),
    ]
    for email, name, raw_pw, role in default_admins:
        exists = conn.execute(
            "SELECT 1 FROM quan_tri_vien WHERE LOWER(email) = ?",
            (email,),
        ).fetchone()
        if not exists:
            conn.execute(
                """
                INSERT INTO quan_tri_vien (email, ten_hien_thi, mat_khau_da_bam, vai_tro, ngay_tao)
                VALUES (?, ?, ?, ?, ?)
                """,
                (email, name, generate_password_hash(raw_pw), role, now_str),
            )

    if not conn.execute("SELECT 1 FROM hang_cho_vi_pham LIMIT 1").fetchone():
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
             hashlib.sha256(b"RP-1028-EVIDENCE").hexdigest(), ""),
        ]
        conn.executemany(
            """
            INSERT INTO hang_cho_vi_pham (
                ma_ho_so, nguon_phat_sinh, ma_nguoi_bi_bao_cao, ten_doi_tuong, trinh_do,
                tien_su, ly_do, so_bao_cao_gop, han_sla_phut, trang_thai, so_mod_dong_thuan,
                sha256_bang_chung, ghi_chu_xu_ly, ngay_tao
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [s + (now_str,) for s in samples],
        )

    if not conn.execute("SELECT 1 FROM khieu_nai_quan_tri LIMIT 1").fetchone():
        appeals_seed = [
            ("#KN-201", "Nguyễn Hải Đăng", "haidang@gmail.com", "Khiếu nại tạm khóa 7 ngày",
             "Tôi bị ngắt mạng đột ngột trong cuộc gọi 1-1, không cố ý rời phòng sớm.", "Chờ xử lý", ""),
            ("#KN-202", "Vũ Thảo Vy", "thaovy@gmail.com", "Yêu cầu gỡ cảnh cáo",
             "Đối tác hiểu nhầm câu đùa tiếng Anh của tôi trong phần mở đầu.", "Chờ xử lý", ""),
            ("#KN-203", "Đỗ Gia Huy", "giahuy@gmail.com", "Báo cáo nhầm tài khoản",
             "Tôi đã nhắc nhở lịch sự trước khi kết thúc cuộc gọi và có lịch sử chat rõ ràng.", "Chờ xử lý", ""),
        ]
        conn.executemany(
            """
            INSERT INTO khieu_nai_quan_tri (
                ma_hien_thi, ten_nguoi_gui, email_nguoi_gui, loai_khieu_nai, noi_dung, trang_thai, phan_hoi, ngay_tao
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [a + (now_str,) for a in appeals_seed],
        )

    if not conn.execute("SELECT 1 FROM bai_tri_thuc LIMIT 1").fetchone():
        kb_seed = [
            ("Hướng dẫn xử lý lỗi micro & âm thanh trong phòng 1-1", "Kỹ thuật",
             "Kiểm tra quyền micro trên trình duyệt Chrome/Edge, tắt tab họp khác và bấm Kiểm tra âm thanh trước khi ghép cặp.", "Đang hiển thị", "Hệ thống"),
            ("Quy trình kháng cáo cảnh cáo vi phạm", "An toàn & Chính sách",
             "Người dùng có thể gửi phiếu khiếu nại trong mục An toàn & Hỗ trợ trong vòng 7 ngày kể từ lúc nhận quyết định.", "Đang hiển thị", "Hệ thống"),
            ("Cách bật chế độ giao diện tối (Dark Mode) và đổi ngôn ngữ", "Trải nghiệm",
             "Nhấn vào ảnh đại diện ở góc phải trên cùng để chuyển nhanh Sáng/Tối hoặc vào Cài đặt để đổi ngôn ngữ VI/EN.", "Đang hiển thị", "Hệ thống"),
        ]
        conn.executemany(
            """
            INSERT INTO bai_tri_thuc (tieu_de, danh_muc, noi_dung, trang_thai, nguoi_tao, ngay_cap_nhat)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [k + (now_str,) for k in kb_seed],
        )

    conn.commit()


def write_audit_log(conn, qtv_id, email_str, action, detail=""):
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ip_addr = request.headers.get("X-Forwarded-For", request.remote_addr or "127.0.0.1")
    conn.execute(
        """
        INSERT INTO nhat_ky_kiem_toan (ma_qtv, email_thuc_hien, hanh_dong, chi_tiet, ip_address, thoi_diem)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (qtv_id, email_str, action, detail, ip_addr, now_str),
    )


def get_admin_shell_context(conn, active_nav, breadcrumb_key=None):
    """Dữ liệu dùng chung cho sidebar đồng bộ, header viên nhộng và thông báo của mọi trang Admin."""
    ensure_admin_schema(conn)
    ensure_home_content_schema(conn)

    admin_id = session.get("admin_id")
    admin_row = None
    if admin_id:
        admin_row = conn.execute(
            "SELECT * FROM quan_tri_vien WHERE ma_qtv = ?",
            (admin_id,),
        ).fetchone()

    if admin_row:
        role = admin_row["vai_tro"] or "Moderator"
        session["admin_name"] = admin_row["ten_hien_thi"]
        session["admin_role"] = role
        session["admin_email"] = admin_row["email"]
        session["admin_avatar"] = admin_row["anh_dai_dien"] or ""
    else:
        role = session.get("admin_role", "Moderator")

    queue_count = conn.execute(
        "SELECT COUNT(*) FROM hang_cho_vi_pham WHERE trang_thai != 'Đã xử lý'"
    ).fetchone()[0]
    appeals_count = conn.execute(
        "SELECT COUNT(*) FROM khieu_nai_quan_tri WHERE trang_thai != 'Đã giải quyết' AND trang_thai != 'Từ chối'"
    ).fetchone()[0]
    support_count = conn.execute(
        "SELECT COUNT(*) FROM phieu_ho_tro WHERE trang_thai != 'Đã đóng' AND trang_thai != 'Đã xử lý'"
    ).fetchone()[0]
    home_counts = count_by_status(conn)

    bc_section, bc_page = BREADCRUMB_MAP.get(
        breadcrumb_key or active_nav,
        ("Hệ thống quản trị", "Tổng quan"),
    )

    return {
        "active_nav": active_nav,
        "admin_profile": admin_row,
        "admin_name": session.get("admin_name", "Quản trị viên"),
        "admin_email": session.get("admin_email", ""),
        "admin_role": role,
        "admin_avatar": session.get("admin_avatar", ""),
        "remaining_sec": getattr(request, "admin_remaining_sec", 27 * 60 + 15),
        "breadcrumb_section": bc_section,
        "breadcrumb_page": bc_page,
        "sb_counts": {
            "queue": queue_count,
            "appeals": appeals_count,
            "support": support_count,
            "home_pending": home_counts.get("cho_duyet", 0),
        },
        "perm_for": lambda feature: get_admin_permission(role, feature),
        "can_manage": lambda feature: can_manage(feature, role),
    }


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
                write_audit_log(
                    conn,
                    admin_id,
                    session.get("admin_email", ""),
                    "Tự động đăng xuất",
                    "Hết thời gian chờ 30 phút",
                )
                conn.commit()
                conn.close()
                for k in SESSION_KEYS:
                    session.pop(k, None)
                flash("Phiên làm việc quản trị đã tự động đăng xuất sau 30 phút không thao tác.", "info")
                return redirect(url_for("admin.login"))
            remaining_seconds = max(60, int(30 * 60 - elapsed))

        session["admin_last_active"] = now_dt.strftime("%Y-%m-%d %H:%M:%S")
        request.admin_remaining_sec = remaining_seconds
        return f(*args, **kwargs)
    return decorated


def _require_manage(feature):
    if can_manage(feature):
        return True
    flash("Tài khoản của bạn chỉ có quyền xem mục này, không có quyền chỉnh sửa hoặc xóa.", "danger")
    return False


@admin_bp.route("/login", methods=["GET", "POST"])
def login():
    if session.get("admin_id"):
        return redirect(url_for("admin.dashboard", tab=role_default_tab(session.get("admin_role"))))

    conn = get_db()
    ensure_admin_schema(conn)
    ensure_home_content_schema(conn)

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
                conn.execute(
                    "UPDATE quan_tri_vien SET so_lan_sai = ?, khoa_den = ? WHERE ma_qtv = ?",
                    (new_fails, lock_str, qtv["ma_qtv"]),
                )
                write_audit_log(conn, qtv["ma_qtv"], email, "Khóa tạm thời 15 phút", "Nhập sai mật khẩu quá 5 lần")
                conn.commit()
                conn.close()
                flash("Bạn đã nhập sai mật khẩu 5 lần. Tài khoản bị khóa trong 15 phút.", "danger")
            else:
                conn.execute(
                    "UPDATE quan_tri_vien SET so_lan_sai = ? WHERE ma_qtv = ?",
                    (new_fails, qtv["ma_qtv"]),
                )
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
        session["admin_avatar"] = qtv["anh_dai_dien"] or ""
        session["admin_last_active"] = now_str
        session.permanent = remember_device
        return redirect(url_for("admin.dashboard", tab=role_default_tab(qtv["vai_tro"])))

    conn.close()
    return render_template("admin/login.html", email="")


@admin_bp.route("/logout")
def logout():
    if session.get("admin_id"):
        conn = get_db()
        ensure_admin_schema(conn)
        write_audit_log(
            conn,
            session.get("admin_id"),
            session.get("admin_email", ""),
            "Đăng xuất chủ động",
            "Kết thúc phiên quản trị",
        )
        conn.commit()
        conn.close()
    for k in SESSION_KEYS:
        session.pop(k, None)
    return redirect(url_for("admin.login"))


@admin_bp.route("/")
@admin_bp.route("/dashboard")
@admin_required
def dashboard():
    conn = get_db()
    ensure_admin_schema(conn)
    ensure_home_content_schema(conn)

    role = session.get("admin_role", "Moderator")
    tab = (request.args.get("tab") or "").strip() or role_default_tab(role)
    if tab not in ("accounts", "catalog", "audit", "queue", "auto", "appeals", "stats", "kb"):
        tab = role_default_tab(role)

    flt = request.args.get("filter", "all")
    q = (request.args.get("q") or "").strip().lower()

    # Đồng bộ báo cáo mới từ bảng bao_cao_vi_pham (safety)
    try:
        user_reports = conn.execute("""
            SELECT bc.ma_bao_cao, bc.ma_hien_thi, bc.ten_doi_tac, bc.trinh_do_doi_tac,
                   bc.nguon_vi_pham, bc.tieu_de_vi_pham, bc.mo_ta_chi_tiet, bc.ngay_gui
            FROM bao_cao_vi_pham bc
            ORDER BY bc.ma_bao_cao DESC LIMIT 20
        """).fetchall()
        for r in user_reports:
            code_id = f"#RP-{1042 + int(r['ma_bao_cao'])}"
            if not conn.execute("SELECT 1 FROM hang_cho_vi_pham WHERE ma_ho_so = ?", (code_id,)).fetchone():
                ev_hash = hashlib.sha256(f"{code_id}-{r['mo_ta_chi_tiet'] or ''}".encode()).hexdigest()
                conn.execute(
                    """
                    INSERT INTO hang_cho_vi_pham (
                        ma_ho_so, nguon_phat_sinh, ma_nguoi_bi_bao_cao, ten_doi_tuong, trinh_do,
                        tien_su, ly_do, so_bao_cao_gop, han_sla_phut, trang_thai, so_mod_dong_thuan,
                        sha256_bang_chung, ghi_chu_xu_ly, ngay_tao
                    ) VALUES (?, ?, NULL, ?, ?, 'Chưa có', ?, 1, 55, 'Chờ xử lý', 0, ?, '', ?)
                    """,
                    (
                        code_id,
                        r["nguon_vi_pham"] or "Cuộc gọi 1-1",
                        r["ten_doi_tac"] or "Người dùng LEATAL",
                        r["trinh_do_doi_tac"] or "B1",
                        r["tieu_de_vi_pham"] or "Vi phạm quy tắc cộng đồng",
                        ev_hash,
                        r["ngay_gui"] or datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    ),
                )
        conn.commit()
    except Exception:
        conn.rollback()

    all_reports = conn.execute(
        "SELECT * FROM hang_cho_vi_pham WHERE trang_thai != 'Đã xử lý' ORDER BY han_sla_phut ASC"
    ).fetchall()

    reports = []
    for item in all_reports:
        if flt == "urgent" and (item["han_sla_phut"] or 0) > 60:
            continue
        if flt == "consensus" and item["trang_thai"] != "Chờ Mod thứ 2":
            continue
        if flt == "call" and item["nguon_phat_sinh"] != "Cuộc gọi 1-1":
            continue
        if q and (
            q not in item["ma_ho_so"].lower()
            and q not in item["ten_doi_tuong"].lower()
            and q not in item["ly_do"].lower()
        ):
            continue
        reports.append(item)

    pending_count = len(all_reports)
    urgent_count = sum(1 for x in all_reports if (x["han_sla_phut"] or 0) <= 60)
    consensus_count = sum(1 for x in all_reports if x["trang_thai"] == "Chờ Mod thứ 2")
    call_count = sum(1 for x in all_reports if x["nguon_phat_sinh"] == "Cuộc gọi 1-1")

    users_count = conn.execute("SELECT COUNT(*) FROM nguoi_dung").fetchone()[0]
    active_users_count = conn.execute(
        "SELECT COUNT(*) FROM nguoi_dung WHERE trang_thai_tai_khoan = 'Hoạt động'"
    ).fetchone()[0]
    sessions_count = conn.execute("SELECT COUNT(*) FROM phien_luyen_tap").fetchone()[0]
    topics = conn.execute("SELECT * FROM chu_de ORDER BY ma_chu_de").fetchall()
    levels = conn.execute("SELECT * FROM trinh_do ORDER BY thu_tu").fetchall()
    logs = conn.execute("SELECT * FROM nhat_ky_kiem_toan ORDER BY ma_nhat_ky DESC LIMIT 40").fetchall()
    admin_accounts = conn.execute(
        "SELECT ma_qtv, email, ten_hien_thi, vai_tro, anh_dai_dien, trang_thai, ngay_tao FROM quan_tri_vien ORDER BY ma_qtv ASC"
    ).fetchall()

    users_query = "SELECT ma_nguoi_dung, email, ten_hien_thi, ma_trinh_do, trang_thai_tai_khoan, ngay_tao FROM nguoi_dung"
    users_params = ()
    if tab == "accounts" and q:
        users_query += " WHERE LOWER(email) LIKE ? OR LOWER(COALESCE(ten_hien_thi, '')) LIKE ?"
        users_params = (f"%{q}%", f"%{q}%")
    users_query += " ORDER BY ma_nguoi_dung DESC LIMIT 30"
    managed_users = conn.execute(users_query, users_params).fetchall()

    appeals = conn.execute("SELECT * FROM khieu_nai_quan_tri ORDER BY ma_khieu_nai DESC").fetchall()
    tickets = conn.execute("SELECT * FROM phieu_ho_tro ORDER BY ma_phieu DESC LIMIT 30").fetchall()
    kb_articles = conn.execute("SELECT * FROM bai_tri_thuc ORDER BY ma_bai DESC").fetchall()

    # Thống kê bổ sung cho Data Analyst & Super Admin
    level_breakdown = conn.execute(
        "SELECT COALESCE(ma_trinh_do, 'Chưa chọn') AS lvl, COUNT(*) AS cnt FROM nguoi_dung GROUP BY COALESCE(ma_trinh_do, 'Chưa chọn') ORDER BY cnt DESC"
    ).fetchall()
    home_content_counts = count_by_status(conn)

    shell = get_admin_shell_context(conn, active_nav=tab, breadcrumb_key=tab)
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
        active_users_count=active_users_count,
        sessions_count=sessions_count,
        topics=topics,
        levels=levels,
        logs=logs,
        admin_accounts=admin_accounts,
        managed_users=managed_users,
        appeals=appeals,
        tickets=tickets,
        kb_articles=kb_articles,
        level_breakdown=level_breakdown,
        home_content_counts=home_content_counts,
        admin_roles=ADMIN_ROLES,
        **shell,
    )


@admin_bp.route("/accounts/action", methods=["POST"])
@admin_required
def accounts_action():
    if not _require_manage("accounts"):
        return redirect(url_for("admin.dashboard", tab="accounts"))

    action = (request.form.get("action") or "").strip()
    conn = get_db()
    ensure_admin_schema(conn)
    ensure_home_content_schema(conn)

    if action == "create_admin":
        email = (request.form.get("email") or "").strip().lower()
        name = (request.form.get("ten_hien_thi") or "").strip()
        role = (request.form.get("vai_tro") or "Moderator").strip()
        password = request.form.get("password") or ""
        if role not in ADMIN_ROLES:
            role = "Moderator"
        if not email or not name or len(password) < 6:
            flash("Vui lòng nhập đủ email, tên hiển thị và mật khẩu tối thiểu 6 ký tự.", "danger")
        elif conn.execute("SELECT 1 FROM quan_tri_vien WHERE LOWER(email) = ?", (email,)).fetchone():
            flash("Email quản trị viên này đã tồn tại.", "danger")
        else:
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            conn.execute(
                """
                INSERT INTO quan_tri_vien (email, ten_hien_thi, mat_khau_da_bam, vai_tro, trang_thai, ngay_tao)
                VALUES (?, ?, ?, ?, 'Hoạt động', ?)
                """,
                (email, name, generate_password_hash(password), role, now_str),
            )
            write_audit_log(conn, session.get("admin_id"), session.get("admin_email"), "Tạo tài khoản quản trị", f"{email} | Vai trò: {role}")
            conn.commit()
            flash(f"Đã tạo tài khoản {name} ({role}).", "success")

    elif action == "update_admin":
        target_id = request.form.get("ma_qtv")
        role = (request.form.get("vai_tro") or "").strip()
        status = (request.form.get("trang_thai") or "").strip()
        if str(target_id) == str(session.get("admin_id")) and status == "Vô hiệu hóa":
            flash("Không thể tự vô hiệu hóa tài khoản đang đăng nhập.", "danger")
        elif target_id and role in ADMIN_ROLES and status in ("Hoạt động", "Vô hiệu hóa"):
            conn.execute(
                "UPDATE quan_tri_vien SET vai_tro = ?, trang_thai = ? WHERE ma_qtv = ?",
                (role, status, target_id),
            )
            write_audit_log(conn, session.get("admin_id"), session.get("admin_email"), "Cập nhật phân quyền QTV", f"ID {target_id} -> {role} ({status})")
            conn.commit()
            flash("Đã cập nhật vai trò và trạng thái tài khoản quản trị.", "success")

    elif action == "delete_admin":
        target_id = request.form.get("ma_qtv")
        if str(target_id) == str(session.get("admin_id")):
            flash("Không thể xóa tài khoản quản trị đang đăng nhập.", "danger")
        elif target_id:
            row = conn.execute("SELECT email FROM quan_tri_vien WHERE ma_qtv = ?", (target_id,)).fetchone()
            if row:
                conn.execute("DELETE FROM quan_tri_vien WHERE ma_qtv = ?", (target_id,))
                write_audit_log(conn, session.get("admin_id"), session.get("admin_email"), "Xóa tài khoản quản trị", row["email"])
                conn.commit()
                flash(f"Đã xóa tài khoản {row['email']}.", "info")

    elif action == "toggle_user_status":
        uid = request.form.get("ma_nguoi_dung")
        new_status = (request.form.get("trang_thai_tai_khoan") or "").strip()
        if uid and new_status in ("Hoạt động", "Tạm khóa", "Bị khóa"):
            conn.execute(
                "UPDATE nguoi_dung SET trang_thai_tai_khoan = ? WHERE ma_nguoi_dung = ?",
                (new_status, uid),
            )
            write_audit_log(conn, session.get("admin_id"), session.get("admin_email"), "Cập nhật trạng thái người dùng", f"User #{uid} -> {new_status}")
            conn.commit()
            flash(f"Đã cập nhật trạng thái người dùng #{uid} thành '{new_status}'.", "success")

    conn.close()
    return redirect(url_for("admin.dashboard", tab="accounts"))


@admin_bp.route("/catalog/action", methods=["POST"])
@admin_required
def catalog_action():
    if not _require_manage("catalog"):
        return redirect(url_for("admin.dashboard", tab="catalog"))

    action = (request.form.get("action") or "").strip()
    conn = get_db()
    ensure_admin_schema(conn)
    ensure_home_content_schema(conn)

    if action == "add_topic":
        code = (request.form.get("ma_chu_de") or "").strip().upper()
        name_en = (request.form.get("ten_tieng_anh") or "").strip()
        name_vi = (request.form.get("ten_tieng_viet") or "").strip()
        lvl_from = (request.form.get("ma_trinh_do_tu") or "A1").strip()
        lvl_to = (request.form.get("ma_trinh_do_den") or "C2").strip()
        if not code or not name_en or not name_vi:
            flash("Vui lòng nhập đầy đủ mã chủ đề, tên tiếng Anh và tên tiếng Việt.", "danger")
        elif conn.execute("SELECT 1 FROM chu_de WHERE ma_chu_de = ?", (code,)).fetchone():
            flash(f"Mã chủ đề {code} đã tồn tại.", "danger")
        else:
            conn.execute(
                "INSERT INTO chu_de (ma_chu_de, ten_tieng_anh, ten_tieng_viet, ma_trinh_do_tu, ma_trinh_do_den, trang_thai) VALUES (?, ?, ?, ?, ?, 'Hiện')",
                (code, name_en, name_vi, lvl_from, lvl_to),
            )
            write_audit_log(conn, session.get("admin_id"), session.get("admin_email"), "Thêm chủ đề luyện nói", f"{code} - {name_en}")
            conn.commit()
            flash(f"Đã thêm chủ đề {name_en}.", "success")

    elif action == "toggle_topic":
        code = (request.form.get("ma_chu_de") or "").strip()
        row = conn.execute("SELECT trang_thai FROM chu_de WHERE ma_chu_de = ?", (code,)).fetchone()
        if row:
            next_st = "Ẩn" if row["trang_thai"] == "Hiện" else "Hiện"
            conn.execute("UPDATE chu_de SET trang_thai = ? WHERE ma_chu_de = ?", (next_st, code))
            write_audit_log(conn, session.get("admin_id"), session.get("admin_email"), "Đổi trạng thái chủ đề", f"{code} -> {next_st}")
            conn.commit()
            flash(f"Chủ đề {code} đã chuyển sang '{next_st}'.", "success")

    elif action == "delete_topic":
        code = (request.form.get("ma_chu_de") or "").strip()
        if code:
            conn.execute("DELETE FROM chu_de WHERE ma_chu_de = ?", (code,))
            write_audit_log(conn, session.get("admin_id"), session.get("admin_email"), "Xóa chủ đề luyện nói", code)
            conn.commit()
            flash(f"Đã xóa chủ đề {code}.", "info")

    conn.close()
    return redirect(url_for("admin.dashboard", tab="catalog"))


@admin_bp.route("/report/action", methods=["POST"])
@admin_required
def report_action():
    if not _require_manage("queue"):
        return redirect(url_for("admin.dashboard", tab="queue"))

    ma_ho_so = (request.form.get("ma_ho_so") or "").strip()
    decision = request.form.get("decision", "warn")
    note = (request.form.get("note") or "").strip()

    conn = get_db()
    ensure_admin_schema(conn)
    ensure_home_content_schema(conn)
    row = conn.execute("SELECT * FROM hang_cho_vi_pham WHERE ma_ho_so = ?", (ma_ho_so,)).fetchone()

    if row:
        if decision == "ban_permanent":
            if row["trang_thai"] == "Chờ Mod thứ 2":
                conn.execute(
                    """
                    UPDATE hang_cho_vi_pham
                    SET trang_thai = 'Đã xử lý', so_mod_dong_thuan = 2, ghi_chu_xu_ly = ?
                    WHERE ma_ho_so = ?
                    """,
                    (note or "Đã khóa vĩnh viễn sau đồng thuận 2 Mod", ma_ho_so),
                )
                if row["ma_nguoi_bi_bao_cao"]:
                    conn.execute(
                        "UPDATE nguoi_dung SET trang_thai_tai_khoan = 'Bị khóa' WHERE ma_nguoi_dung = ?",
                        (row["ma_nguoi_bi_bao_cao"],),
                    )
                write_audit_log(
                    conn,
                    session.get("admin_id"),
                    session.get("admin_email"),
                    "Đồng thuận khóa vĩnh viễn",
                    f"Hồ sơ {ma_ho_so} ({row['ten_doi_tuong']})",
                )
                flash(f"Đã xác nhận đồng thuận Mod thứ 2 và khóa vĩnh viễn đối tượng trong hồ sơ {ma_ho_so}.", "success")
            else:
                conn.execute(
                    """
                    UPDATE hang_cho_vi_pham
                    SET trang_thai = 'Chờ Mod thứ 2', so_mod_dong_thuan = 1, ghi_chu_xu_ly = ?
                    WHERE ma_ho_so = ?
                    """,
                    (note or "Đề xuất khóa vĩnh viễn - Chờ Mod thứ 2 phê duyệt", ma_ho_so),
                )
                write_audit_log(
                    conn,
                    session.get("admin_id"),
                    session.get("admin_email"),
                    "Đề xuất khóa vĩnh viễn",
                    f"Hồ sơ {ma_ho_so} chuyển sang chờ Mod thứ 2",
                )
                flash(f"Đã ghi nhận đề xuất khóa vĩnh viễn cho {ma_ho_so}. Hồ sơ chuyển sang trạng thái 'Chờ Mod thứ 2'.", "info")
        else:
            label_map = {
                "warn": "Gửi cảnh cáo vi phạm",
                "temp_ban": "Tạm khóa tài khoản 7 ngày",
                "dismiss": "Bác bỏ báo cáo (Không vi phạm)",
            }
            action_label = label_map.get(decision, "Đã xử lý")
            conn.execute(
                """
                UPDATE hang_cho_vi_pham
                SET trang_thai = 'Đã xử lý', ghi_chu_xu_ly = ?
                WHERE ma_ho_so = ?
                """,
                (note or action_label, ma_ho_so),
            )
            write_audit_log(
                conn,
                session.get("admin_id"),
                session.get("admin_email"),
                action_label,
                f"Hồ sơ {ma_ho_so} ({row['ten_doi_tuong']})",
            )
            flash(f"Đã xử lý hồ sơ {ma_ho_so}: {action_label}.", "success")

        conn.commit()
    conn.close()
    return redirect(url_for("admin.dashboard", tab="queue"))


@admin_bp.route("/appeals/action", methods=["POST"])
@admin_required
def appeals_action():
    if not _require_manage("appeals"):
        return redirect(url_for("admin.dashboard", tab="appeals"))

    appeal_id = request.form.get("ma_khieu_nai")
    status = (request.form.get("trang_thai") or "").strip()
    reply = (request.form.get("phan_hoi") or "").strip()

    if appeal_id and status in ("Đã giải quyết", "Từ chối", "Chờ xử lý"):
        conn = get_db()
        ensure_admin_schema(conn)
        conn.execute(
            """
            UPDATE khieu_nai_quan_tri
            SET trang_thai = ?, phan_hoi = ?, nguoi_xu_ly = ?
            WHERE ma_khieu_nai = ?
            """,
            (status, reply, session.get("admin_name", ""), appeal_id),
        )
        write_audit_log(
            conn,
            session.get("admin_id"),
            session.get("admin_email"),
            f"Xử lý khiếu nại -> {status}",
            f"Khiếu nại #{appeal_id}",
        )
        conn.commit()
        conn.close()
        flash("Đã cập nhật kết quả xử lý khiếu nại.", "success")
    return redirect(url_for("admin.dashboard", tab="appeals"))


@admin_bp.route("/kb/action", methods=["POST"])
@admin_required
def kb_action():
    if not _require_manage("kb"):
        return redirect(url_for("admin.dashboard", tab="kb"))

    action = (request.form.get("action") or "").strip()
    conn = get_db()
    ensure_admin_schema(conn)
    ensure_home_content_schema(conn)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    if action == "reply_ticket":
        ticket_id = request.form.get("ma_phieu")
        status = (request.form.get("trang_thai") or "Đang xử lý").strip()
        reply = (request.form.get("phan_hoi_ky_thuat") or "").strip()
        if ticket_id and status in ("Đang xử lý", "Đã xử lý", "Đã đóng"):
            conn.execute(
                "UPDATE phieu_ho_tro SET trang_thai = ?, phan_hoi_ky_thuat = ? WHERE ma_phieu = ?",
                (status, reply, ticket_id),
            )
            write_audit_log(conn, session.get("admin_id"), session.get("admin_email"), "Phản hồi phiếu hỗ trợ", f"Phiếu #{ticket_id} -> {status}")
            conn.commit()
            flash("Đã cập nhật phản hồi phiếu hỗ trợ.", "success")

    elif action == "save_kb":
        kb_id = (request.form.get("ma_bai") or "").strip()
        title = (request.form.get("tieu_de") or "").strip()
        cat = (request.form.get("danh_muc") or "Hướng dẫn").strip()
        body = (request.form.get("noi_dung") or "").strip()
        if title and body:
            if kb_id.isdigit():
                conn.execute(
                    "UPDATE bai_tri_thuc SET tieu_de = ?, danh_muc = ?, noi_dung = ?, ngay_cap_nhat = ? WHERE ma_bai = ?",
                    (title, cat, body, now_str, int(kb_id)),
                )
                write_audit_log(conn, session.get("admin_id"), session.get("admin_email"), "Sửa bài tri thức", title)
            else:
                conn.execute(
                    "INSERT INTO bai_tri_thuc (tieu_de, danh_muc, noi_dung, trang_thai, nguoi_tao, ngay_cap_nhat) VALUES (?, ?, ?, 'Đang hiển thị', ?, ?)",
                    (title, cat, body, session.get("admin_name", ""), now_str),
                )
                write_audit_log(conn, session.get("admin_id"), session.get("admin_email"), "Thêm bài tri thức", title)
            conn.commit()
            flash("Đã lưu bài viết tri thức.", "success")

    elif action == "delete_kb":
        kb_id = request.form.get("ma_bai")
        if kb_id:
            conn.execute("DELETE FROM bai_tri_thuc WHERE ma_bai = ?", (kb_id,))
            write_audit_log(conn, session.get("admin_id"), session.get("admin_email"), "Xóa bài tri thức", f"ID #{kb_id}")
            conn.commit()
            flash("Đã xóa bài viết tri thức.", "info")

    conn.close()
    return redirect(url_for("admin.dashboard", tab="kb"))


@admin_bp.route("/stats/export")
@admin_required
def stats_export():
    if not _require_manage("stats"):
        return redirect(url_for("admin.dashboard", tab="stats"))

    conn = get_db()
    ensure_admin_schema(conn)
    ensure_home_content_schema(conn)
    ensure_home_content_schema(conn)
    users_count = conn.execute("SELECT COUNT(*) FROM nguoi_dung").fetchone()[0]
    sessions_count = conn.execute("SELECT COUNT(*) FROM phien_luyen_tap").fetchone()[0]
    pending_reports = conn.execute("SELECT COUNT(*) FROM hang_cho_vi_pham WHERE trang_thai != 'Đã xử lý'").fetchone()[0]
    open_tickets = conn.execute("SELECT COUNT(*) FROM phieu_ho_tro WHERE trang_thai != 'Đã đóng'").fetchone()[0]
    home_counts = count_by_status(conn)
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Chi so", "Gia tri"])
    writer.writerow(["Tong nguoi dung", users_count])
    writer.writerow(["Tong phien luyen noi", sessions_count])
    writer.writerow(["Ho so vi pham cho xu ly", pending_reports])
    writer.writerow(["Phieu ho tro dang mo", open_tickets])
    writer.writerow(["Noi dung trang chu cho duyet", home_counts.get("cho_duyet", 0)])
    writer.writerow(["Noi dung trang chu dang hien thi", home_counts.get("da_duyet", 0)])

    csv_bytes = ("\ufeff" + output.getvalue()).encode("utf-8")
    return Response(
        csv_bytes,
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=leatal-admin-stats.csv"},
    )


@admin_bp.route("/profile", methods=["GET", "POST"])
@admin_required
def profile():
    conn = get_db()
    ensure_admin_schema(conn)
    ensure_home_content_schema(conn)
    admin_id = session.get("admin_id")
    qtv = conn.execute("SELECT * FROM quan_tri_vien WHERE ma_qtv = ?", (admin_id,)).fetchone()
    if not qtv:
        conn.close()
        return redirect(url_for("admin.logout"))

    if request.method == "POST":
        action = (request.form.get("action") or "update_profile").strip()
        if action == "update_profile":
            name = (request.form.get("ten_hien_thi") or "").strip()
            phone = (request.form.get("so_dien_thoai") or "").strip()
            note = (request.form.get("ghi_chu_noi_bo") or "").strip()
            remove_avatar = bool(request.form.get("remove_avatar"))
            avatar_data = qtv["anh_dai_dien"] or ""

            if not name:
                flash("Tên hiển thị không được để trống.", "danger")
                shell = get_admin_shell_context(conn, active_nav="profile", breadcrumb_key="profile")
                conn.close()
                return render_template("admin/profile.html", **shell)

            if remove_avatar:
                avatar_data = ""
            else:
                file = request.files.get("anh_dai_dien")
                if file and file.filename:
                    allowed_ext = (".png", ".jpg", ".jpeg", ".webp")
                    if not file.filename.lower().endswith(allowed_ext):
                        flash("Chỉ hỗ trợ ảnh đại diện định dạng PNG, JPG hoặc WEBP.", "danger")
                        shell = get_admin_shell_context(conn, active_nav="profile", breadcrumb_key="profile")
                        conn.close()
                        return render_template("admin/profile.html", **shell)
                    try:
                        avatar_data = image_file_to_data_url(file, max_size=(400, 400), quality=82)
                    except Exception:
                        flash("Không thể đọc tệp ảnh tải lên. Hãy chọn ảnh khác.", "danger")
                        shell = get_admin_shell_context(conn, active_nav="profile", breadcrumb_key="profile")
                        conn.close()
                        return render_template("admin/profile.html", **shell)

            conn.execute(
                """
                UPDATE quan_tri_vien
                SET ten_hien_thi = ?, so_dien_thoai = ?, ghi_chu_noi_bo = ?, anh_dai_dien = ?
                WHERE ma_qtv = ?
                """,
                (name, phone, note, avatar_data, admin_id),
            )
            write_audit_log(conn, admin_id, qtv["email"], "Cập nhật hồ sơ quản trị", f"Tên: {name}")
            conn.commit()
            session["admin_name"] = name
            session["admin_avatar"] = avatar_data
            flash("Đã cập nhật thông tin cá nhân và ảnh đại diện.", "success")

        elif action == "change_password":
            current_pw = request.form.get("current_password") or ""
            new_pw = request.form.get("new_password") or ""
            confirm_pw = request.form.get("confirm_password") or ""
            if not check_password_hash(qtv["mat_khau_da_bam"], current_pw):
                flash("Mật khẩu hiện tại không chính xác.", "danger")
            elif len(new_pw) < 6:
                flash("Mật khẩu mới phải có ít nhất 6 ký tự.", "danger")
            elif new_pw != confirm_pw:
                flash("Xác nhận mật khẩu mới không khớp.", "danger")
            else:
                conn.execute(
                    "UPDATE quan_tri_vien SET mat_khau_da_bam = ? WHERE ma_qtv = ?",
                    (generate_password_hash(new_pw), admin_id),
                )
                write_audit_log(conn, admin_id, qtv["email"], "Đổi mật khẩu quản trị", "Cập nhật thành công")
                conn.commit()
                flash("Đã đổi mật khẩu đăng nhập thành công.", "success")

        conn.close()
        return redirect(url_for("admin.profile"))

    shell = get_admin_shell_context(conn, active_nav="profile", breadcrumb_key="profile")
    conn.close()
    return render_template("admin/profile.html", **shell)


@admin_bp.route("/api/notifications")
@admin_required
def api_notifications():
    conn = get_db()
    ensure_admin_schema(conn)
    ensure_home_content_schema(conn)
    ensure_home_content_schema(conn)

    admin_id = session.get("admin_id")
    qtv = conn.execute("SELECT notif_seen_at FROM quan_tri_vien WHERE ma_qtv = ?", (admin_id,)).fetchone()
    seen_at = (qtv["notif_seen_at"] if qtv else "") or ""

    items = []
    # 1. Hồ sơ vi phạm chờ xử lý
    for r in conn.execute(
        "SELECT ma_ho_so, ten_doi_tuong, ly_do, trang_thai, ngay_tao FROM hang_cho_vi_pham WHERE trang_thai != 'Đã xử lý' ORDER BY han_sla_phut ASC LIMIT 4"
    ).fetchall():
        ts = r["ngay_tao"] or ""
        items.append({
            "id": f"rp-{r['ma_ho_so']}",
            "type": "report",
            "title": f"Hồ sơ {r['ma_ho_so']} ({r['trang_thai']})",
            "body": f"{r['ten_doi_tuong']} • {r['ly_do']}",
            "time": ts,
            "is_read": bool(seen_at and (not ts or ts <= seen_at)),
            "link": url_for("admin.dashboard", tab="queue"),
        })

    # 2. Nội dung Trang chủ chờ duyệt
    home_pending = count_by_status(conn).get("cho_duyet", 0)
    if home_pending > 0:
        latest_hc = conn.execute(
            "SELECT tieu_de_en, ngay_tao FROM noi_dung_trang_chu WHERE trang_thai = 'cho_duyet' ORDER BY ma_noi_dung DESC LIMIT 1"
        ).fetchone()
        ts = (latest_hc["ngay_tao"] if latest_hc else "") or ""
        items.append({
            "id": "home-pending",
            "type": "content",
            "title": f"{home_pending} nội dung Trang chủ chờ duyệt",
            "body": f"Mới nhất: {latest_hc['tieu_de_en'] if latest_hc else 'Bản nháp API'}",
            "time": ts,
            "is_read": bool(seen_at and (not ts or ts <= seen_at)),
            "link": url_for("admin.home_content", tab="cho_duyet"),
        })

    # 3. Khiếu nại chờ xử lý
    for ap in conn.execute(
        "SELECT ma_hien_thi, ten_nguoi_gui, loai_khieu_nai, ngay_tao FROM khieu_nai_quan_tri WHERE trang_thai = 'Chờ xử lý' ORDER BY ma_khieu_nai DESC LIMIT 3"
    ).fetchall():
        ts = ap["ngay_tao"] or ""
        items.append({
            "id": f"ap-{ap['ma_hien_thi']}",
            "type": "appeal",
            "title": f"Khiếu nại {ap['ma_hien_thi']} từ {ap['ten_nguoi_gui']}",
            "body": ap["loai_khieu_nai"],
            "time": ts,
            "is_read": bool(seen_at and (not ts or ts <= seen_at)),
            "link": url_for("admin.dashboard", tab="appeals"),
        })

    # 4. Phiếu hỗ trợ đang mở
    for tk in conn.execute(
        "SELECT ma_hien_thi, tieu_de, ngay_gui FROM phieu_ho_tro WHERE trang_thai = 'Đang xử lý' ORDER BY ma_phieu DESC LIMIT 3"
    ).fetchall():
        ts = tk["ngay_gui"] or ""
        items.append({
            "id": f"tk-{tk['ma_hien_thi']}",
            "type": "support",
            "title": f"Phiếu hỗ trợ {tk['ma_hien_thi']}",
            "body": tk["tieu_de"],
            "time": ts,
            "is_read": bool(seen_at and (not ts or ts <= seen_at)),
            "link": url_for("admin.dashboard", tab="kb"),
        })

    conn.close()
    unread_count = sum(1 for item in items if not item["is_read"])
    return jsonify({"ok": True, "unread_count": unread_count, "items": items})


@admin_bp.route("/api/notifications/read", methods=["POST"])
@admin_required
def api_notifications_read():
    conn = get_db()
    ensure_admin_schema(conn)
    ensure_home_content_schema(conn)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        "UPDATE quan_tri_vien SET notif_seen_at = ? WHERE ma_qtv = ?",
        (now_str, session.get("admin_id")),
    )
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


import modules.admin.home_content_routes  # noqa: E402,F401

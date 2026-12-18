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

# Phân quyền chặt chẽ theo nhiệm vụ thực tế từng đối tượng:
# "manage" = toàn quyền xem/thao tác; "view" = chỉ xem, không sửa/tạo/xóa.
ROLE_PERMISSIONS = {
    "Super Admin": {
        "accounts": "manage",
        "catalog": "manage",
        "audit": "view",
        "queue": "view",
        "home_content": "view",
        "appeals": "view",
        "stats": "view",
        "kb": "view",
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
    "accounts:admins": ("Tài khoản & Phân quyền", "Quản trị viên nội bộ"),
    "accounts:learners": ("Tài khoản & Phân quyền", "Người học trên nền tảng"),
    "catalog": ("Quản trị hệ thống", "Danh mục & Cấu hình"),
    "catalog:topics": ("Danh mục & Cấu hình", "Chủ đề luyện nói"),
    "catalog:levels": ("Danh mục & Cấu hình", "Khung trình độ CEFR"),
    "catalog:goals": ("Danh mục & Cấu hình", "Mục tiêu luyện tập"),
    "audit": ("Quản trị hệ thống", "Nhật ký kiểm toán"),
    "queue": ("Kiểm duyệt vi phạm", "Báo cáo vi phạm"),
    "auto": ("Kiểm duyệt vi phạm", "Giám sát tự động"),
    "sanctions": ("Kiểm duyệt vi phạm", "Chế tài & Mở khóa"),
    "home_content": ("Kiểm duyệt vi phạm", "Nội dung Trang chủ"),
    "appeals": ("Kiểm duyệt vi phạm", "Xử lý khiếu nại"),
    "stats": ("Thống kê hệ thống", "Tổng quan vận hành"),
    "stats:overview": ("Thống kê hệ thống", "Tổng quan vận hành"),
    "stats:analytics": ("Thống kê hệ thống", "Phân tích người học & chủ đề"),
    "stats:safety": ("Thống kê hệ thống", "An toàn & nội dung"),
    "kb": ("Hỗ trợ & Tri thức", "Phiếu hỗ trợ người học"),
    "kb:tickets": ("Hỗ trợ & Tri thức", "Phiếu hỗ trợ người học"),
    "kb:articles": ("Hỗ trợ & Tri thức", "Thư viện tri thức (FAQ)"),
    "profile": ("Tài khoản quản trị", "Cài đặt thông tin cá nhân"),
}

DEFAULT_SUB_BY_TAB = {
    "accounts": "admins",
    "catalog": "topics",
    "stats": "overview",
    "kb": "tickets",
}

SESSION_KEYS = (
    "admin_id",
    "admin_email",
    "admin_name",
    "admin_role",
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


def _safe_scalar(conn, sql, params=(), default=0):
    try:
        row = conn.execute(sql, params).fetchone()
        return row[0] if row and row[0] is not None else default
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        return default


def _safe_fetchall(conn, sql, params=()):
    try:
        return conn.execute(sql, params).fetchall()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        return []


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
            mod_de_xuat_id INTEGER,
            sha256_bang_chung TEXT,
            ghi_chu_xu_ly TEXT,
            ngay_tao TEXT,
            ngay_xu_ly TEXT DEFAULT ''
        )
    """)

    hc_cols = _table_columns(conn, "hang_cho_vi_pham")
    for col_name, col_def in (
        ("mod_de_xuat_id", "INTEGER"),
        ("ngay_xu_ly", "TEXT DEFAULT ''"),
    ):
        if col_name not in hc_cols:
            conn.execute(f"ALTER TABLE hang_cho_vi_pham ADD COLUMN {col_name} {col_def}")

    conn.execute("""
        CREATE TABLE IF NOT EXISTS khieu_nai_quan_tri (
            ma_khieu_nai INTEGER PRIMARY KEY AUTOINCREMENT,
            ma_hien_thi TEXT NOT NULL UNIQUE,
            ma_phieu_goc INTEGER,
            ma_nguoi_gui INTEGER,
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

    kn_cols = _table_columns(conn, "khieu_nai_quan_tri")
    for col_name, col_def in (
        ("ma_phieu_goc", "INTEGER"),
        ("ma_nguoi_gui", "INTEGER"),
    ):
        if col_name not in kn_cols:
            conn.execute(f"ALTER TABLE khieu_nai_quan_tri ADD COLUMN {col_name} {col_def}")

    conn.execute("""
        CREATE TABLE IF NOT EXISTS bao_cao_vi_pham (
            ma_bao_cao INTEGER PRIMARY KEY AUTOINCREMENT,
            ma_hien_thi TEXT NOT NULL,
            ma_nguoi_bao_cao INTEGER NOT NULL,
            ma_nguoi_bi_bao_cao INTEGER,
            ten_doi_tac TEXT NOT NULL,
            trinh_do_doi_tac TEXT DEFAULT 'B1',
            nguon_vi_pham TEXT NOT NULL,
            tieu_de_vi_pham TEXT NOT NULL,
            mo_ta_chi_tiet TEXT,
            trang_thai TEXT NOT NULL DEFAULT 'Đang xem xét',
            phan_hoi_xu_ly TEXT,
            ngay_gui TEXT NOT NULL
        )
    """)

    bc_cols = _table_columns(conn, "bao_cao_vi_pham")
    if "ma_nguoi_bi_bao_cao" not in bc_cols:
        conn.execute("ALTER TABLE bao_cao_vi_pham ADD COLUMN ma_nguoi_bi_bao_cao INTEGER")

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

    conn.execute("""
        CREATE TABLE IF NOT EXISTS quy_tac_kiem_duyet (
            ma_quy_tac TEXT PRIMARY KEY,
            ten_quy_tac TEXT NOT NULL,
            dieu_kien TEXT NOT NULL,
            hanh_dong TEXT NOT NULL,
            muc_do TEXT NOT NULL DEFAULT 'Tự động',
            dang_bat INTEGER NOT NULL DEFAULT 1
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

    # Quy tắc nghiệp vụ thực tế R1-R4 cho hệ thống kiểm duyệt tự động
    rules_seed = [
        ("R1", "Cảnh báo từ khóa nhạy cảm nội dung Trang chủ",
         "Phát hiện từ khóa nhạy cảm (SENSITIVE_KEYWORDS) khi nạp từ API hoặc nhập thủ công",
         "Gắn thẻ cảnh báo đỏ trước khi Kiểm duyệt viên duyệt đăng", "Tự động", 1),
        ("R2", "Gom nhóm báo cáo trùng đối tượng",
         "Phát hiện nhiều báo cáo cùng nhắm vào một đối tượng đang chờ xử lý",
         "Tăng so_bao_cao_gop và rút ngắn hạn SLA xuống mức ưu tiên", "Tự động", 1),
        ("R3", "Ưu tiên hồ sơ vi phạm khẩn cấp (SLA ≤ 60 phút)",
         "Báo cáo xuất phát từ cuộc gọi 1-1 hoặc có tiền sử vi phạm",
         "Đánh dấu nhãn Khẩn cấp SLA và xếp đầu hàng chờ xử lý", "Tự động", 1),
        ("R4", "Đồng thuận 2 Kiểm duyệt viên khi khóa vĩnh viễn",
         "Moderator đề xuất quyết định khóa vĩnh viễn tài khoản người dùng",
         "Chuyển trạng thái sang 'Chờ Mod thứ 2' để kiểm duyệt chéo trước khi khóa", "Bắt buộc", 1),
    ]
    for r in rules_seed:
        if not conn.execute("SELECT 1 FROM quy_tac_kiem_duyet WHERE ma_quy_tac = ?", (r[0],)).fetchone():
            conn.execute(
                "INSERT INTO quy_tac_kiem_duyet (ma_quy_tac, ten_quy_tac, dieu_kien, hanh_dong, muc_do, dang_bat) VALUES (?, ?, ?, ?, ?, ?)",
                r,
            )

    conn.commit()


def _sync_real_safety_queues(conn):
    """Đồng bộ dữ liệu thực từ bao_cao_vi_pham và phieu_ho_tro sang hàng chờ kiểm duyệt & khiếu nại."""
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # 1. Đồng bộ báo cáo vi phạm thực từ người dùng (bao_cao_vi_pham)
    bc_cols = _table_columns(conn, "bao_cao_vi_pham")
    has_target_uid_col = "ma_nguoi_bi_bao_cao" in bc_cols
    select_target_col = "bc.ma_nguoi_bi_bao_cao" if has_target_uid_col else "NULL AS ma_nguoi_bi_bao_cao"

    try:
        user_reports = conn.execute(
            f"""
            SELECT bc.ma_bao_cao, bc.ma_hien_thi, {select_target_col},
                   bc.ten_doi_tac, bc.trinh_do_doi_tac, bc.nguon_vi_pham,
                   bc.tieu_de_vi_pham, bc.mo_ta_chi_tiet, bc.trang_thai, bc.ngay_gui
            FROM bao_cao_vi_pham bc
            ORDER BY bc.ma_bao_cao DESC LIMIT 50
            """
        ).fetchall()
    except Exception as exc:
        print("[SYNC REPORTS ERROR - SELECT]", exc, flush=True)
        try:
            conn.rollback()
        except Exception:
            pass
        user_reports = []

    for r in user_reports:
        code_id = (r["ma_hien_thi"] or "").strip()
        if not code_id or code_id == "#RP-NEW":
            code_id = f"#RP-{1042 + int(r['ma_bao_cao'])}"

        try:
            if not conn.execute("SELECT 1 FROM hang_cho_vi_pham WHERE ma_ho_so = ?", (code_id,)).fetchone():
                target_name = r["ten_doi_tac"] or "Người dùng LEATAL"
                target_uid = r["ma_nguoi_bi_bao_cao"]

                if not target_uid:
                    target_user = _safe_fetchall(
                        conn,
                        "SELECT ma_nguoi_dung FROM nguoi_dung WHERE LOWER(COALESCE(ten_hien_thi, '')) = LOWER(?) LIMIT 1",
                        (target_name,),
                    )
                    target_uid = target_user[0]["ma_nguoi_dung"] if target_user else None

                # Quy tắc R2: ưu tiên gom nhóm theo ID thật (ma_nguoi_bi_bao_cao)
                if target_uid and has_target_uid_col:
                    dup_count = _safe_scalar(
                        conn,
                        "SELECT COUNT(*) FROM bao_cao_vi_pham WHERE ma_nguoi_bi_bao_cao = ?",
                        (target_uid,),
                        default=1,
                    )
                else:
                    dup_count = _safe_scalar(
                        conn,
                        "SELECT COUNT(*) FROM bao_cao_vi_pham WHERE LOWER(ten_doi_tac) = LOWER(?)",
                        (target_name,),
                        default=1,
                    )

                sla_mins = 20 if dup_count > 1 else (45 if "1-1" in (r["nguon_vi_pham"] or "") else 120)
                st = "Đã xử lý" if r["trang_thai"] == "Đã xử lý" else "Chờ xử lý"
                ev_hash = hashlib.sha256(f"{code_id}-{r['mo_ta_chi_tiet'] or ''}".encode()).hexdigest()

                conn.execute(
                    """
                    INSERT INTO hang_cho_vi_pham (
                        ma_ho_so, nguon_phat_sinh, ma_nguoi_bi_bao_cao, ten_doi_tuong, trinh_do,
                        tien_su, ly_do, so_bao_cao_gop, han_sla_phut, trang_thai, so_mod_dong_thuan,
                        sha256_bang_chung, ghi_chu_xu_ly, ngay_tao
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, '', ?)
                    """,
                    (
                        code_id,
                        r["nguon_vi_pham"] or "Từ phiên gọi 1-1",
                        target_uid,
                        target_name,
                        r["trinh_do_doi_tac"] or "B1",
                        f"Đã từng bị báo cáo {dup_count - 1} lần" if dup_count > 1 else "Chưa có",
                        r["tieu_de_vi_pham"] or "Vi phạm quy tắc cộng đồng",
                        max(1, int(dup_count)),
                        sla_mins,
                        st,
                        ev_hash,
                        r["ngay_gui"] or now_str,
                    ),
                )
        except Exception as exc:
            print(f"[SYNC REPORTS ERROR - INSERT {code_id}]", exc, flush=True)
            try:
                conn.rollback()
            except Exception:
                pass

    # 2. Đồng bộ phiếu khiếu nại / an toàn thực từ phieu_ho_tro sang khieu_nai_quan_tri
    appeal_tickets = _safe_fetchall(
        conn,
        """
        SELECT p.ma_phieu, p.ma_hien_thi, p.ma_nguoi_gui, p.danh_muc, p.tieu_de, p.noi_dung,
               p.trang_thai, p.phan_hoi_ky_thuat, p.ngay_gui,
               u.ten_hien_thi, u.email
        FROM phieu_ho_tro p
        LEFT JOIN nguoi_dung u ON u.ma_nguoi_dung = p.ma_nguoi_gui
        WHERE LOWER(p.danh_muc) LIKE '%khiếu nại%'
           OR LOWER(p.danh_muc) LIKE '%kháng cáo%'
           OR LOWER(p.danh_muc) LIKE '%an toàn%'
           OR LOWER(p.tieu_de) LIKE '%mở khóa%'
        ORDER BY p.ma_phieu DESC LIMIT 30
        """,
    )
    for t in appeal_tickets:
        code_id = (t["ma_hien_thi"] or "").strip() or f"#KN-{t['ma_phieu']}"
        try:
            if not conn.execute("SELECT 1 FROM khieu_nai_quan_tri WHERE ma_hien_thi = ?", (code_id,)).fetchone():
                mapped_status = "Đã giải quyết" if t["trang_thai"] in ("Đã xử lý", "Đã phản hồi", "Đã đóng") else "Chờ xử lý"
                conn.execute(
                    """
                    INSERT INTO khieu_nai_quan_tri (
                        ma_hien_thi, ma_phieu_goc, ma_nguoi_gui, ten_nguoi_gui, email_nguoi_gui,
                        loai_khieu_nai, noi_dung, trang_thai, phan_hoi, nguoi_xu_ly, ngay_tao
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?)
                    """,
                    (
                        code_id,
                        t["ma_phieu"],
                        t["ma_nguoi_gui"],
                        t["ten_hien_thi"] or f"Người học #{t['ma_nguoi_gui']}",
                        t["email"] or "",
                        t["tieu_de"] or t["danh_muc"],
                        t["noi_dung"] or "",
                        mapped_status,
                        t["phan_hoi_ky_thuat"] or "",
                        t["ngay_gui"] or now_str,
                    ),
                )
        except Exception as exc:
            print(f"[SYNC APPEALS ERROR - INSERT {code_id}]", exc, flush=True)
            try:
                conn.rollback()
            except Exception:
                pass

    conn.commit()


def _notify_user(conn, user_id, notif_type, title, body, link="/safety/", ma_doi_tuong=None):
    """Gửi thông báo thật vào bảng thong_bao (đúng schema) cho người dùng sau khi kiểm duyệt/hỗ trợ."""
    if not user_id:
        return
    try:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            """
            INSERT INTO thong_bao (
                ma_nguoi_nhan, loai_thong_bao, tieu_de, noi_dung,
                lien_ket, ma_doi_tuong, da_doc, ngay_tao
            )
            VALUES (?, ?, ?, ?, ?, ?, 0, ?)
            """,
            (
                int(user_id),
                notif_type,
                title,
                body,
                link,
                int(ma_doi_tuong) if ma_doi_tuong is not None and str(ma_doi_tuong).isdigit() else None,
                now_str,
            ),
        )
        conn.commit()
    except Exception as exc:
        print(f"[NOTIFY_USER ERROR] uid={user_id}: {exc}", flush=True)
        try:
            conn.rollback()
        except Exception:
            pass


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
        session.pop("admin_avatar", None)
    else:
        role = session.get("admin_role", "Moderator")

    queue_count = _safe_scalar(
        conn,
        "SELECT COUNT(*) FROM hang_cho_vi_pham WHERE trang_thai != 'Đã xử lý'",
    )
    appeals_count = _safe_scalar(
        conn,
        "SELECT COUNT(*) FROM khieu_nai_quan_tri WHERE trang_thai != 'Đã giải quyết' AND trang_thai != 'Từ chối'",
    )
    support_count = _safe_scalar(
        conn,
        "SELECT COUNT(*) FROM phieu_ho_tro WHERE trang_thai = 'Đang xử lý'",
    )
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
        "admin_avatar": (admin_row["anh_dai_dien"] or "") if admin_row else "",
        "remaining_sec": getattr(request, "admin_remaining_sec", 27 * 60 + 15),
        "breadcrumb_section": bc_section,
        "breadcrumb_page": bc_page,
        "sb_counts": {
            "queue": queue_count,
            "appeals": appeals_count,
            "support": support_count,
            "home_pending": home_counts.get("cho_duyet", 0),
            "mod_total": queue_count + home_counts.get("cho_duyet", 0),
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
    flash("Tài khoản của bạn chỉ có quyền xem mục này, không có quyền xử lý, chỉnh sửa hoặc tạo mới.", "danger")
    return False


@admin_bp.route("/login", methods=["GET", "POST"])
def login():
    if session.get("admin_id"):
        return redirect(url_for("admin.dashboard", tab=role_default_tab(session.get("admin_role"))))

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
        session.pop("admin_avatar", None)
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
    session.pop("admin_avatar", None)
    return redirect(url_for("admin.login"))


@admin_bp.route("/")
@admin_bp.route("/dashboard")
@admin_required
def dashboard():
    conn = get_db()
    ensure_admin_schema(conn)
    ensure_home_content_schema(conn)
    _sync_real_safety_queues(conn)

    role = session.get("admin_role", "Moderator")
    tab = (request.args.get("tab") or "").strip() or role_default_tab(role)
    if tab not in ("accounts", "catalog", "audit", "queue", "auto", "sanctions", "appeals", "stats", "kb"):
        tab = role_default_tab(role)

    allowed_subs = {
        "accounts": ("admins", "learners"),
        "catalog": ("topics", "levels", "goals"),
        "stats": ("overview", "analytics", "safety"),
        "kb": ("tickets", "articles"),
    }
    sub = (request.args.get("sub") or "").strip()
    if tab in allowed_subs and sub not in allowed_subs[tab]:
        sub = DEFAULT_SUB_BY_TAB[tab]

    flt = request.args.get("filter", "locked" if tab == "sanctions" else "all")
    q = (request.args.get("q") or "").strip().lower()
    today_prefix = datetime.now().strftime("%Y-%m-%d")

    all_reports = _safe_fetchall(
        conn,
        "SELECT * FROM hang_cho_vi_pham WHERE trang_thai != 'Đã xử lý' ORDER BY han_sla_phut ASC",
    )
    resolved_reports_count = _safe_scalar(
        conn,
        "SELECT COUNT(*) FROM hang_cho_vi_pham WHERE trang_thai = 'Đã xử lý'",
    )
    resolved_today_count = _safe_scalar(
        conn,
        "SELECT COUNT(*) FROM hang_cho_vi_pham WHERE trang_thai = 'Đã xử lý' AND ngay_xu_ly LIKE ?",
        (f"{today_prefix}%",),
    )

    if tab == "queue" and flt == "resolved":
        reports = _safe_fetchall(
            conn,
            "SELECT * FROM hang_cho_vi_pham WHERE trang_thai = 'Đã xử lý' ORDER BY ngay_xu_ly DESC",
        )
    else:
        reports = []
        for item in all_reports:
            if flt == "urgent" and (item["han_sla_phut"] or 0) > 60:
                continue
            if flt == "consensus" and item["trang_thai"] != "Chờ Mod thứ 2":
                continue
            if flt == "call" and "1-1" not in (item["nguon_phat_sinh"] or ""):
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
    call_count = sum(1 for x in all_reports if "1-1" in (x["nguon_phat_sinh"] or ""))
    total_reports_all = pending_count + resolved_reports_count
    if total_reports_all > 0:
        sla_rate = round(((total_reports_all - urgent_count) / total_reports_all) * 100, 1)
    else:
        sla_rate = 100.0

    # Số liệu thực từ toàn bộ các bảng nghiệp vụ
    users_count = _safe_scalar(conn, "SELECT COUNT(*) FROM nguoi_dung")
    active_users_count = _safe_scalar(
        conn,
        "SELECT COUNT(*) FROM nguoi_dung WHERE trang_thai_tai_khoan = 'Hoạt động'",
    )
    locked_users_count = _safe_scalar(
        conn,
        "SELECT COUNT(*) FROM nguoi_dung WHERE trang_thai_tai_khoan IN ('Tạm khóa', 'Bị khóa')",
    )
    sessions_rows = _safe_fetchall(
        conn,
        "SELECT thoi_diem_bat_dau, thoi_diem_ket_thuc, COALESCE(thoi_luong_giay, 0) AS dur, trang_thai FROM phien_luyen_tap",
    )
    sessions_count = len(sessions_rows)
    completed_sessions_count = sum(1 for sr in sessions_rows if sr["trang_thai"] in ("Hoàn thành", "Đã kết thúc"))
    total_practice_secs = 0
    for sr in sessions_rows:
        dur = int(sr["dur"] or 0)
        if dur <= 0 and sr["thoi_diem_bat_dau"] and sr["thoi_diem_ket_thuc"]:
            try:
                t1 = datetime.strptime(sr["thoi_diem_bat_dau"][:19], "%Y-%m-%d %H:%M:%S")
                t2 = datetime.strptime(sr["thoi_diem_ket_thuc"][:19], "%Y-%m-%d %H:%M:%S")
                dur = max(0, int((t2 - t1).total_seconds()))
            except Exception:
                dur = 0
        total_practice_secs += dur
    total_practice_mins = round(total_practice_secs / 60.0, 1)
    ratings_count = _safe_scalar(conn, "SELECT COUNT(*) FROM danh_gia_phien")
    avg_rating = round(float(_safe_scalar(conn, "SELECT COALESCE(AVG(diem_sao), 0) FROM danh_gia_phien", default=0)), 1)
    friends_count = _safe_scalar(conn, "SELECT COUNT(*) FROM ban_be WHERE trang_thai = 'Đang hoạt động'")
    messages_count = _safe_scalar(conn, "SELECT COUNT(*) FROM tin_nhan WHERE da_thu_hoi = 0")
    active_blocks_count = _safe_scalar(conn, "SELECT COUNT(*) FROM chan WHERE ngay_bo_chan IS NULL")

    topics = _safe_fetchall(conn, "SELECT * FROM chu_de ORDER BY ma_chu_de")
    levels = _safe_fetchall(conn, "SELECT * FROM trinh_do ORDER BY thu_tu")
    goals = _safe_fetchall(conn, "SELECT * FROM muc_tieu ORDER BY ma_muc_tieu")

    logs_sql = "SELECT * FROM nhat_ky_kiem_toan WHERE 1=1"
    logs_params = []
    if tab == "audit" and q:
        logs_sql += " AND (LOWER(COALESCE(email_thuc_hien, '')) LIKE ? OR LOWER(hanh_dong) LIKE ? OR LOWER(COALESCE(chi_tiet, '')) LIKE ?)"
        logs_params.extend((f"%{q}%", f"%{q}%", f"%{q}%"))
    if tab == "audit" and flt != "all":
        filter_terms = {
            "login": ("Đăng nhập", "Đăng xuất", "Khóa tạm"),
            "role": ("quản trị", "phân quyền", "trạng thái", "chủ đề", "trình độ", "mục tiêu"),
            "mod": ("vi phạm", "khóa vĩnh viễn", "cảnh cáo", "khiếu nại", "quy tắc"),
            "content": ("Trang chủ",),
            "kb": ("tri thức", "hỗ trợ"),
        }
        terms = filter_terms.get(flt, ())
        if terms:
            like_parts = " OR ".join("LOWER(hanh_dong) LIKE ?" for _ in terms)
            logs_sql += f" AND ({like_parts})"
            logs_params.extend(f"%{t.lower()}%" for t in terms)
    logs_sql += " ORDER BY ma_nhat_ky DESC LIMIT 60"
    logs = _safe_fetchall(conn, logs_sql, tuple(logs_params))

    admin_accounts = _safe_fetchall(
        conn,
        "SELECT ma_qtv, email, ten_hien_thi, vai_tro, anh_dai_dien, trang_thai, khoa_den, ngay_tao FROM quan_tri_vien ORDER BY ma_qtv ASC",
    )

    users_query = "SELECT ma_nguoi_dung, email, ten_hien_thi, ma_trinh_do, trang_thai_tai_khoan, ngay_tao FROM nguoi_dung WHERE 1=1"
    users_params = []
    if (tab == "accounts" and sub == "learners") or tab == "sanctions":
        if flt == "active":
            users_query += " AND trang_thai_tai_khoan = 'Hoạt động'"
        elif flt == "locked":
            users_query += " AND trang_thai_tai_khoan IN ('Tạm khóa', 'Bị khóa')"
        if q:
            users_query += " AND (LOWER(email) LIKE ? OR LOWER(COALESCE(ten_hien_thi, '')) LIKE ?)"
            users_params.extend((f"%{q}%", f"%{q}%"))
    if tab == "sanctions":
        users_query += " ORDER BY CASE WHEN trang_thai_tai_khoan IN ('Tạm khóa', 'Bị khóa') THEN 0 ELSE 1 END, ma_nguoi_dung DESC LIMIT 50"
    else:
        users_query += " ORDER BY ma_nguoi_dung DESC LIMIT 50"
    managed_users = _safe_fetchall(conn, users_query, tuple(users_params))

    appeals_sql = "SELECT * FROM khieu_nai_quan_tri"
    appeals_params = ()
    if tab == "appeals" and flt in ("Chờ xử lý", "Đã giải quyết", "Từ chối"):
        appeals_sql += " WHERE trang_thai = ?"
        appeals_params = (flt,)
    appeals_sql += " ORDER BY ma_khieu_nai DESC"
    appeals = _safe_fetchall(conn, appeals_sql, appeals_params)

    tickets_sql = """
        SELECT p.*, u.ten_hien_thi AS ten_nguoi_gui, u.email AS email_nguoi_gui
        FROM phieu_ho_tro p
        LEFT JOIN nguoi_dung u ON u.ma_nguoi_dung = p.ma_nguoi_gui
    """
    tickets_params = ()
    if tab == "kb" and flt in ("Đang xử lý", "Đã phản hồi", "Đã xử lý", "Đã đóng"):
        tickets_sql += " WHERE p.trang_thai = ?"
        tickets_params = (flt,)
    tickets_sql += " ORDER BY p.ma_phieu DESC LIMIT 40"
    tickets = _safe_fetchall(conn, tickets_sql, tickets_params)

    kb_articles = _safe_fetchall(conn, "SELECT * FROM bai_tri_thuc ORDER BY ma_bai DESC")
    auto_rules = _safe_fetchall(conn, "SELECT * FROM quy_tac_kiem_duyet ORDER BY ma_quy_tac ASC")
    flagged_home_items = _safe_fetchall(
        conn,
        "SELECT ma_noi_dung, loai_noi_dung, tieu_de_en, trang_thai, du_lieu_phu FROM noi_dung_trang_chu WHERE du_lieu_phu LIKE '%\"canh_bao\": [\"%' ORDER BY ma_noi_dung DESC LIMIT 15",
    )
    rule_hits = {
        "R1": len(flagged_home_items),
        "R2": sum(1 for x in all_reports if (x["so_bao_cao_gop"] or 1) > 1),
        "R3": urgent_count,
        "R4": consensus_count,
    }

    level_breakdown = _safe_fetchall(
        conn,
        "SELECT COALESCE(ma_trinh_do, 'Chưa chọn') AS lvl, COUNT(*) AS cnt FROM nguoi_dung GROUP BY COALESCE(ma_trinh_do, 'Chưa chọn') ORDER BY cnt DESC",
    )
    top_topics_stats = _safe_fetchall(
        conn,
        """
        SELECT COALESCE(c.ten_tieng_viet, p.ma_chu_de, 'Chưa phân loại') AS topic_name, COUNT(*) AS cnt
        FROM phien_luyen_tap p
        LEFT JOIN chu_de c ON c.ma_chu_de = p.ma_chu_de
        GROUP BY COALESCE(c.ten_tieng_viet, p.ma_chu_de, 'Chưa phân loại')
        ORDER BY cnt DESC LIMIT 6
        """,
    )
    home_content_counts = count_by_status(conn)

    breadcrumb_key = f"{tab}:{sub}" if sub else tab
    shell = get_admin_shell_context(conn, active_nav=tab, breadcrumb_key=breadcrumb_key)
    conn.close()

    return render_template(
        "admin/dashboard.html",
        tab=tab,
        sub=sub,
        flt=flt,
        q=q,
        reports=reports,
        pending_count=pending_count,
        resolved_reports_count=resolved_reports_count,
        resolved_today_count=resolved_today_count,
        urgent_count=urgent_count,
        consensus_count=consensus_count,
        call_count=call_count,
        sla_rate=sla_rate,
        users_count=users_count,
        active_users_count=active_users_count,
        locked_users_count=locked_users_count,
        sessions_count=sessions_count,
        completed_sessions_count=completed_sessions_count,
        total_practice_mins=total_practice_mins,
        ratings_count=ratings_count,
        avg_rating=avg_rating,
        friends_count=friends_count,
        messages_count=messages_count,
        active_blocks_count=active_blocks_count,
        topics=topics,
        levels=levels,
        goals=goals,
        logs=logs,
        admin_accounts=admin_accounts,
        managed_users=managed_users,
        appeals=appeals,
        tickets=tickets,
        kb_articles=kb_articles,
        auto_rules=auto_rules,
        rule_hits=rule_hits,
        flagged_home_items=flagged_home_items,
        level_breakdown=level_breakdown,
        top_topics_stats=top_topics_stats,
        home_content_counts=home_content_counts,
        admin_roles=ADMIN_ROLES,
        **shell,
    )


@admin_bp.route("/accounts/action", methods=["POST"])
@admin_required
def accounts_action():
    if not _require_manage("accounts"):
        return redirect(url_for("admin.dashboard", tab="accounts", sub="admins"))

    action = (request.form.get("action") or "").strip()
    conn = get_db()
    ensure_admin_schema(conn)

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
                "UPDATE quan_tri_vien SET vai_tro = ?, trang_thai = ?, so_lan_sai = 0, khoa_den = NULL WHERE ma_qtv = ?",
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

    conn.close()
    return redirect(url_for("admin.dashboard", tab="accounts", sub="admins"))


@admin_bp.route("/sanction/action", methods=["POST"])
@admin_required
def sanction_action():
    """KD-04-02: Chỉ Moderator mới có quyền tạm khóa, khóa hoặc mở khóa tài khoản người học trong Kiểm duyệt vi phạm."""
    if not _require_manage("queue"):
        return redirect(url_for("admin.dashboard", tab="sanctions"))

    uid = request.form.get("ma_nguoi_dung")
    new_status = (request.form.get("trang_thai_tai_khoan") or "").strip()
    reason = (request.form.get("ly_do") or "").strip()

    if uid and new_status in ("Hoạt động", "Tạm khóa", "Bị khóa"):
        conn = get_db()
        ensure_admin_schema(conn)
        user_row = conn.execute(
            "SELECT ma_nguoi_dung, email, ten_hien_thi, trang_thai_tai_khoan FROM nguoi_dung WHERE ma_nguoi_dung = ?",
            (uid,),
        ).fetchone()
        if user_row:
            conn.execute(
                "UPDATE nguoi_dung SET trang_thai_tai_khoan = ? WHERE ma_nguoi_dung = ?",
                (new_status, uid),
            )
            status_action_label = {
                "Hoạt động": "Mở khóa tài khoản người học (KD-04-02)",
                "Tạm khóa": "Tạm khóa tài khoản người học (KD-04-02)",
                "Bị khóa": "Khóa tài khoản người học (KD-04-02)",
            }[new_status]
            detail_msg = f"User #{uid} ({user_row['email']}): {user_row['trang_thai_tai_khoan']} -> {new_status}"
            if reason:
                detail_msg += f" | Lý do: {reason}"
            write_audit_log(conn, session.get("admin_id"), session.get("admin_email"), status_action_label, detail_msg)
            conn.commit()
            _notify_user(
                conn,
                uid,
                "safety",
                f"Cập nhật trạng thái tài khoản: {new_status}",
                reason or f"Kiểm duyệt viên đã cập nhật trạng thái tài khoản của bạn thành '{new_status}'.",
                "/safety/",
            )
            flash(f"Đã cập nhật chế tài người học #{uid} ({user_row['ten_hien_thi'] or user_row['email']}) -> '{new_status}'.", "success")
        conn.close()

    next_filter = request.form.get("filter") or "locked"
    return redirect(url_for("admin.dashboard", tab="sanctions", filter=next_filter))


@admin_bp.route("/catalog/action", methods=["POST"])
@admin_required
def catalog_action():
    if not _require_manage("catalog"):
        return redirect(url_for("admin.dashboard", tab="catalog"))

    action = (request.form.get("action") or "").strip()
    conn = get_db()
    ensure_admin_schema(conn)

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

    elif action == "toggle_level":
        code = (request.form.get("ma_trinh_do") or "").strip()
        row = conn.execute("SELECT trang_thai FROM trinh_do WHERE ma_trinh_do = ?", (code,)).fetchone()
        if row:
            next_st = "Ẩn" if row["trang_thai"] == "Hiện" else "Hiện"
            conn.execute("UPDATE trinh_do SET trang_thai = ? WHERE ma_trinh_do = ?", (next_st, code))
            write_audit_log(conn, session.get("admin_id"), session.get("admin_email"), "Đổi trạng thái trình độ", f"{code} -> {next_st}")
            conn.commit()
            flash(f"Trình độ {code} đã chuyển sang '{next_st}'.", "success")

    elif action == "add_goal":
        code = (request.form.get("ma_muc_tieu") or "").strip().upper()
        name = (request.form.get("ten_muc_tieu") or "").strip()
        if not code or not name:
            flash("Vui lòng nhập đầy đủ mã mục tiêu và tên mục tiêu.", "danger")
        elif conn.execute("SELECT 1 FROM muc_tieu WHERE ma_muc_tieu = ?", (code,)).fetchone():
            flash(f"Mã mục tiêu {code} đã tồn tại.", "danger")
        else:
            conn.execute("INSERT INTO muc_tieu (ma_muc_tieu, ten_muc_tieu, trang_thai) VALUES (?, ?, 'Hiện')", (code, name))
            write_audit_log(conn, session.get("admin_id"), session.get("admin_email"), "Thêm mục tiêu luyện tập", f"{code} - {name}")
            conn.commit()
            flash(f"Đã thêm mục tiêu '{name}'.", "success")

    elif action == "toggle_goal":
        code = (request.form.get("ma_muc_tieu") or "").strip()
        row = conn.execute("SELECT trang_thai FROM muc_tieu WHERE ma_muc_tieu = ?", (code,)).fetchone()
        if row:
            next_st = "Ẩn" if row["trang_thai"] == "Hiện" else "Hiện"
            conn.execute("UPDATE muc_tieu SET trang_thai = ? WHERE ma_muc_tieu = ?", (next_st, code))
            write_audit_log(conn, session.get("admin_id"), session.get("admin_email"), "Đổi trạng thái mục tiêu", f"{code} -> {next_st}")
            conn.commit()
            flash(f"Mục tiêu {code} đã chuyển sang '{next_st}'.", "success")

    conn.close()
    next_sub = "levels" if action == "toggle_level" else ("goals" if action in ("add_goal", "toggle_goal") else "topics")
    return redirect(url_for("admin.dashboard", tab="catalog", sub=next_sub))


@admin_bp.route("/rules/toggle", methods=["POST"])
@admin_required
def toggle_auto_rule():
    if not _require_manage("queue"):
        return redirect(url_for("admin.dashboard", tab="auto"))

    rule_id = (request.form.get("ma_quy_tac") or "").strip()
    conn = get_db()
    ensure_admin_schema(conn)
    row = conn.execute("SELECT dang_bat, ten_quy_tac FROM quy_tac_kiem_duyet WHERE ma_quy_tac = ?", (rule_id,)).fetchone()
    if row:
        next_val = 0 if row["dang_bat"] else 1
        conn.execute("UPDATE quy_tac_kiem_duyet SET dang_bat = ? WHERE ma_quy_tac = ?", (next_val, rule_id))
        write_audit_log(
            conn,
            session.get("admin_id"),
            session.get("admin_email"),
            "Cập nhật quy tắc tự động",
            f"{rule_id} ({row['ten_quy_tac']}) -> {'Bật' if next_val else 'Tắt'}",
        )
        conn.commit()
        flash(f"Đã {'bật' if next_val else 'tạm tắt'} quy tắc {rule_id}.", "success")
    conn.close()
    return redirect(url_for("admin.dashboard", tab="auto"))


def _resolve_target_user_id(conn, row):
    """Lấy ma_nguoi_bi_bao_cao từ hàng chờ; nếu NULL thì dò lại theo tên hiển thị hoặc username."""
    target_uid = row["ma_nguoi_bi_bao_cao"]
    if target_uid:
        return target_uid

    target_name = (row["ten_doi_tuong"] or "").strip()
    if not target_name:
        return None

    found = conn.execute(
        """
        SELECT ma_nguoi_dung
        FROM nguoi_dung
        WHERE LOWER(COALESCE(ten_hien_thi, '')) = LOWER(?)
           OR LOWER(COALESCE(username, '')) = LOWER(?)
        LIMIT 1
        """,
        (target_name, target_name),
    ).fetchone()
    if found:
        uid = found["ma_nguoi_dung"]
        conn.execute(
            "UPDATE hang_cho_vi_pham SET ma_nguoi_bi_bao_cao = ? WHERE ma_ho_so = ?",
            (uid, row["ma_ho_so"]),
        )
        return uid
    return None


@admin_bp.route("/report/action", methods=["POST"])
@admin_required
def report_action():
    if not _require_manage("queue"):
        return redirect(url_for("admin.dashboard", tab="queue"))

    ma_ho_so = (request.form.get("ma_ho_so") or "").strip()
    decision = (request.form.get("decision") or "warn").strip()
    note = (request.form.get("note") or "").strip()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    print(f"[REPORT_ACTION] role={session.get('admin_role')} ma_ho_so={ma_ho_so!r} decision={decision!r}", flush=True)

    conn = get_db()
    ensure_admin_schema(conn)
    row = conn.execute(
        "SELECT * FROM hang_cho_vi_pham WHERE TRIM(ma_ho_so) = ?",
        (ma_ho_so,),
    ).fetchone()

    if not row:
        print(f"[REPORT_ACTION] NOT FOUND ma_ho_so={ma_ho_so!r}", flush=True)
        flash(f"Không tìm thấy hồ sơ '{ma_ho_so}' trong cơ sở dữ liệu.", "danger")
        conn.close()
        return redirect(url_for("admin.dashboard", tab="queue"))

    current_admin_id = session.get("admin_id")
    if decision == "ban_permanent":
        if row["trang_thai"] == "Chờ Mod thứ 2":
            if row["mod_de_xuat_id"] and str(row["mod_de_xuat_id"]) == str(current_admin_id):
                conn.close()
                flash("Hồ sơ này đang chờ một Moderator khác xác nhận đồng thuận lần 2.", "warning")
                return redirect(url_for("admin.dashboard", tab="queue"))

            final_note = note or "Đã khóa vĩnh viễn sau đồng thuận 2 Mod"
            conn.execute(
                """
                UPDATE hang_cho_vi_pham
                SET trang_thai = 'Đã xử lý', so_mod_dong_thuan = 2, ghi_chu_xu_ly = ?, ngay_xu_ly = ?
                WHERE ma_ho_so = ?
                """,
                (final_note, now_str, row["ma_ho_so"]),
            )
            target_uid = _resolve_target_user_id(conn, row)
            if target_uid:
                conn.execute(
                    "UPDATE nguoi_dung SET trang_thai_tai_khoan = 'Bị khóa' WHERE ma_nguoi_dung = ?",
                    (target_uid,),
                )
            conn.execute(
                "UPDATE bao_cao_vi_pham SET trang_thai = 'Đã xử lý', phan_hoi_xu_ly = ? WHERE ma_hien_thi = ?",
                (final_note, row["ma_ho_so"]),
            )
            write_audit_log(
                conn,
                current_admin_id,
                session.get("admin_email"),
                "Đồng thuận khóa vĩnh viễn",
                f"Hồ sơ {row['ma_ho_so']} ({row['ten_doi_tuong']})",
            )
            conn.commit()  # Lưu chắc chắn UPDATE vào Neon trước khi gửi thông báo

            if target_uid:
                _notify_user(
                    conn,
                    target_uid,
                    "safety",
                    f"Tài khoản đã bị khóa vĩnh viễn ({row['ma_ho_so']})",
                    f"Kết luận từ Kiểm duyệt viên: {final_note}",
                    "/safety/?section=reports",
                )
            src_rp = _safe_fetchall(conn, "SELECT ma_nguoi_bao_cao FROM bao_cao_vi_pham WHERE ma_hien_thi = ?", (row["ma_ho_so"],))
            for rp in src_rp:
                _notify_user(
                    conn,
                    rp["ma_nguoi_bao_cao"],
                    "report",
                    f"Đã xử lý báo cáo {row['ma_ho_so']}",
                    f"Kết luận của Kiểm duyệt viên: {final_note}",
                    "/safety/?section=reports",
                )
            flash(f"Đã xác nhận đồng thuận Mod thứ 2 và khóa vĩnh viễn đối tượng trong hồ sơ {row['ma_ho_so']}.", "success")
        else:
            conn.execute(
                """
                UPDATE hang_cho_vi_pham
                SET trang_thai = 'Chờ Mod thứ 2', so_mod_dong_thuan = 1, mod_de_xuat_id = ?, ghi_chu_xu_ly = ?
                WHERE ma_ho_so = ?
                """,
                (current_admin_id, note or "Đề xuất khóa vĩnh viễn - Chờ Mod thứ 2 phê duyệt", row["ma_ho_so"]),
            )
            write_audit_log(
                conn,
                current_admin_id,
                session.get("admin_email"),
                "Đề xuất khóa vĩnh viễn",
                f"Hồ sơ {row['ma_ho_so']} chuyển sang chờ Mod thứ 2",
            )
            conn.commit()
            flash(f"Đã ghi nhận đề xuất khóa vĩnh viễn cho {row['ma_ho_so']}. Hồ sơ chuyển sang trạng thái 'Chờ Mod thứ 2'.", "info")
    else:
        label_map = {
            "warn": "Gửi cảnh cáo vi phạm",
            "temp_ban": "Tạm khóa tài khoản 7 ngày",
            "dismiss": "Bác bỏ báo cáo (Không vi phạm)",
        }
        action_label = label_map.get(decision, "Đã xử lý")
        final_note = note or action_label
        conn.execute(
            """
            UPDATE hang_cho_vi_pham
            SET trang_thai = 'Đã xử lý', ghi_chu_xu_ly = ?, ngay_xu_ly = ?
            WHERE ma_ho_so = ?
            """,
            (final_note, now_str, row["ma_ho_so"]),
        )
        target_uid = None
        if decision == "temp_ban":
            target_uid = _resolve_target_user_id(conn, row)
            print(f"[REPORT_ACTION] temp_ban target_uid={target_uid!r} ma_ho_so={row['ma_ho_so']!r}", flush=True)
            if target_uid:
                conn.execute(
                    "UPDATE nguoi_dung SET trang_thai_tai_khoan = 'Tạm khóa' WHERE ma_nguoi_dung = ?",
                    (target_uid,),
                )
        conn.execute(
            "UPDATE bao_cao_vi_pham SET trang_thai = 'Đã xử lý', phan_hoi_xu_ly = ? WHERE ma_hien_thi = ?",
            (final_note, row["ma_ho_so"]),
        )
        write_audit_log(
            conn,
            current_admin_id,
            session.get("admin_email"),
            action_label,
            f"Hồ sơ {row['ma_ho_so']} ({row['ten_doi_tuong']})",
        )
        conn.commit()  # Lưu chắc chắn UPDATE vào Neon trước khi gửi thông báo

        if decision == "temp_ban" and target_uid:
            _notify_user(
                conn,
                target_uid,
                "safety",
                f"Tài khoản đã bị tạm khóa 7 ngày ({row['ma_ho_so']})",
                f"Kết luận từ Kiểm duyệt viên: {final_note}",
                "/safety/?section=reports",
            )
        src_rp = _safe_fetchall(conn, "SELECT ma_nguoi_bao_cao FROM bao_cao_vi_pham WHERE ma_hien_thi = ?", (row["ma_ho_so"],))
        for rp in src_rp:
            _notify_user(
                conn,
                rp["ma_nguoi_bao_cao"],
                "report",
                f"Đã xử lý báo cáo {row['ma_ho_so']}",
                f"Kết luận của Kiểm duyệt viên: {final_note}",
                "/safety/?section=reports",
            )
        flash(f"Đã xử lý hồ sơ {row['ma_ho_so']}: {action_label}.", "success")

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
        row = conn.execute("SELECT * FROM khieu_nai_quan_tri WHERE ma_khieu_nai = ?", (appeal_id,)).fetchone()
        if row:
            conn.execute(
                """
                UPDATE khieu_nai_quan_tri
                SET trang_thai = ?, phan_hoi = ?, nguoi_xu_ly = ?
                WHERE ma_khieu_nai = ?
                """,
                (status, reply, session.get("admin_name", ""), appeal_id),
            )
            if status == "Đã giải quyết" and request.form.get("unlock_account") == "1" and row["ma_nguoi_gui"]:
                conn.execute(
                    "UPDATE nguoi_dung SET trang_thai_tai_khoan = 'Hoạt động' WHERE ma_nguoi_dung = ?",
                    (row["ma_nguoi_gui"],),
                )
            if row["ma_phieu_goc"]:
                ticket_st = "Đã phản hồi" if status in ("Đã giải quyết", "Từ chối") else "Đang xử lý"
                conn.execute(
                    "UPDATE phieu_ho_tro SET trang_thai = ?, phan_hoi_ky_thuat = ? WHERE ma_phieu = ?",
                    (ticket_st, reply or status, row["ma_phieu_goc"]),
                )
            write_audit_log(
                conn,
                session.get("admin_id"),
                session.get("admin_email"),
                f"Xử lý khiếu nại -> {status}",
                f"Khiếu nại {row['ma_hien_thi']}",
            )
            conn.commit()
            if row["ma_nguoi_gui"]:
                _notify_user(
                    conn,
                    row["ma_nguoi_gui"],
                    "support",
                    f"Kết quả khiếu nại {row['ma_hien_thi']}: {status}",
                    reply or "Kiểm duyệt viên đã cập nhật kết quả xử lý khiếu nại của bạn.",
                    "/safety/?section=support",
                )
            flash("Đã cập nhật kết quả xử lý khiếu nại.", "success")
        conn.close()
    return redirect(url_for("admin.dashboard", tab="appeals"))


@admin_bp.route("/kb/action", methods=["POST"])
@admin_required
def kb_action():
    if not _require_manage("kb"):
        return redirect(url_for("admin.dashboard", tab="kb"))

    action = (request.form.get("action") or "").strip()
    conn = get_db()
    ensure_admin_schema(conn)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    if action == "reply_ticket":
        ticket_id = request.form.get("ma_phieu")
        status = (request.form.get("trang_thai") or "Đã phản hồi").strip()
        reply = (request.form.get("phan_hoi_ky_thuat") or "").strip()
        if ticket_id and status in ("Đang xử lý", "Đã phản hồi", "Đã xử lý", "Đã đóng"):
            tk = conn.execute("SELECT * FROM phieu_ho_tro WHERE ma_phieu = ?", (ticket_id,)).fetchone()
            if tk:
                conn.execute(
                    "UPDATE phieu_ho_tro SET trang_thai = ?, phan_hoi_ky_thuat = ? WHERE ma_phieu = ?",
                    (status, reply, ticket_id),
                )
                write_audit_log(conn, session.get("admin_id"), session.get("admin_email"), "Phản hồi phiếu hỗ trợ", f"Phiếu {tk['ma_hien_thi']} -> {status}")
                conn.commit()
                _notify_user(
                    conn,
                    tk["ma_nguoi_gui"],
                    "support",
                    f"Phản hồi phiếu hỗ trợ {tk['ma_hien_thi']}",
                    reply or f"Trạng thái mới: {status}",
                    "/safety/?section=support",
                )
                flash("Đã cập nhật phản hồi phiếu hỗ trợ.", "success")

    elif action == "forward_to_mod":
        ticket_id = request.form.get("ma_phieu")
        if ticket_id:
            tk = conn.execute(
                """
                SELECT p.*, u.ten_hien_thi AS ten_nguoi_gui, u.email AS email_nguoi_gui
                FROM phieu_ho_tro p
                LEFT JOIN nguoi_dung u ON u.ma_nguoi_dung = p.ma_nguoi_gui
                WHERE p.ma_phieu = ?
                """,
                (ticket_id,),
            ).fetchone()
            if tk:
                if not conn.execute("SELECT 1 FROM khieu_nai_quan_tri WHERE ma_phieu_goc = ?", (tk["ma_phieu"],)).fetchone():
                    conn.execute(
                        """
                        INSERT INTO khieu_nai_quan_tri (ma_hien_thi, ma_phieu_goc, ma_nguoi_gui, ten_nguoi_gui, email_nguoi_gui, loai_khieu_nai, noi_dung, trang_thai, ngay_tao)
                        VALUES (?, ?, ?, ?, ?, ?, ?, 'Chờ xử lý', ?)
                        """,
                        (
                            tk["ma_hien_thi"],
                            tk["ma_phieu"],
                            tk["ma_nguoi_gui"],
                            tk["ten_nguoi_gui"] or f"User #{tk['ma_nguoi_gui']}",
                            tk["email_nguoi_gui"] or "",
                            tk["tieu_de"] or "Chuyển tiếp từ Hỗ trợ",
                            tk["noi_dung"] or "",
                            now_str,
                        ),
                    )
                conn.execute(
                    "UPDATE phieu_ho_tro SET trang_thai = 'Đã chuyển Kiểm duyệt', phan_hoi_ky_thuat = ? WHERE ma_phieu = ?",
                    ("Phiếu đã được Nhân viên hỗ trợ chuyển sang Kiểm duyệt viên xem xét (HT-02-01).", tk["ma_phieu"]),
                )
                write_audit_log(conn, session.get("admin_id"), session.get("admin_email"), "Chuyển tiếp phiếu sang Kiểm duyệt", f"Phiếu {tk['ma_hien_thi']}")
                conn.commit()
                _notify_user(
                    conn,
                    tk["ma_nguoi_gui"],
                    "support",
                    f"Phiếu {tk['ma_hien_thi']} đã chuyển sang Kiểm duyệt viên",
                    "Nhân viên hỗ trợ đã chuyển tiếp yêu cầu của bạn sang bộ phận Kiểm duyệt để xem xét theo đúng thẩm quyền.",
                    "/safety/?section=support",
                )
                flash(f"Đã chuyển tiếp phiếu {tk['ma_hien_thi']} sang Kiểm duyệt viên xử lý.", "success")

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
    next_sub = "articles" if action in ("save_kb", "delete_kb") else "tickets"
    return redirect(url_for("admin.dashboard", tab="kb", sub=next_sub))


@admin_bp.route("/stats/export")
@admin_required
def stats_export():
    if not _require_manage("stats"):
        return redirect(url_for("admin.dashboard", tab="stats"))

    conn = get_db()
    ensure_admin_schema(conn)
    ensure_home_content_schema(conn)
    users_count = _safe_scalar(conn, "SELECT COUNT(*) FROM nguoi_dung")
    active_users = _safe_scalar(conn, "SELECT COUNT(*) FROM nguoi_dung WHERE trang_thai_tai_khoan = 'Hoạt động'")
    sessions_count = _safe_scalar(conn, "SELECT COUNT(*) FROM phien_luyen_tap")
    total_mins = round(_safe_scalar(conn, "SELECT COALESCE(SUM(thoi_luong_giay), 0) FROM phien_luyen_tap") / 60.0, 1)
    avg_rating = round(float(_safe_scalar(conn, "SELECT COALESCE(AVG(diem_sao), 0) FROM danh_gia_phien", default=0)), 1)
    pending_reports = _safe_scalar(conn, "SELECT COUNT(*) FROM hang_cho_vi_pham WHERE trang_thai != 'Đã xử lý'")
    resolved_reports = _safe_scalar(conn, "SELECT COUNT(*) FROM hang_cho_vi_pham WHERE trang_thai = 'Đã xử lý'")
    open_tickets = _safe_scalar(conn, "SELECT COUNT(*) FROM phieu_ho_tro WHERE trang_thai = 'Đang xử lý'")
    home_counts = count_by_status(conn)
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Chi so", "Gia tri"])
    writer.writerow(["Tong nguoi dung", users_count])
    writer.writerow(["Nguoi dung dang hoat dong", active_users])
    writer.writerow(["Tong phien luyen noi", sessions_count])
    writer.writerow(["Tong phut luyen noi", total_mins])
    writer.writerow(["Diem danh gia trung binh", avg_rating])
    writer.writerow(["Ho so vi pham cho xu ly", pending_reports])
    writer.writerow(["Ho so vi pham da xu ly", resolved_reports])
    writer.writerow(["Phieu ho tro dang cho", open_tickets])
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
            session.pop("admin_avatar", None)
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
    _sync_real_safety_queues(conn)

    admin_id = session.get("admin_id")
    qtv = conn.execute("SELECT notif_seen_at FROM quan_tri_vien WHERE ma_qtv = ?", (admin_id,)).fetchone()
    seen_at = (qtv["notif_seen_at"] if qtv else "") or ""

    items = []
    for r in _safe_fetchall(
        conn,
        "SELECT ma_ho_so, ten_doi_tuong, ly_do, trang_thai, ngay_tao FROM hang_cho_vi_pham WHERE trang_thai != 'Đã xử lý' ORDER BY han_sla_phut ASC LIMIT 4",
    ):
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

    home_pending = count_by_status(conn).get("cho_duyet", 0)
    if home_pending > 0:
        latest_hc = _safe_fetchall(
            conn,
            "SELECT tieu_de_en, ngay_tao FROM noi_dung_trang_chu WHERE trang_thai = 'cho_duyet' ORDER BY ma_noi_dung DESC LIMIT 1",
        )
        ts = (latest_hc[0]["ngay_tao"] if latest_hc else "") or ""
        items.append({
            "id": "home-pending",
            "type": "content",
            "title": f"{home_pending} nội dung Trang chủ chờ duyệt",
            "body": f"Mới nhất: {latest_hc[0]['tieu_de_en'] if latest_hc else 'Bản nháp API'}",
            "time": ts,
            "is_read": bool(seen_at and (not ts or ts <= seen_at)),
            "link": url_for("admin.home_content", tab="cho_duyet"),
        })

    for ap in _safe_fetchall(
        conn,
        "SELECT ma_hien_thi, ten_nguoi_gui, loai_khieu_nai, ngay_tao FROM khieu_nai_quan_tri WHERE trang_thai = 'Chờ xử lý' ORDER BY ma_khieu_nai DESC LIMIT 3",
    ):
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

    for tk in _safe_fetchall(
        conn,
        "SELECT ma_hien_thi, tieu_de, ngay_gui FROM phieu_ho_tro WHERE trang_thai = 'Đang xử lý' ORDER BY ma_phieu DESC LIMIT 3",
    ):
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
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        "UPDATE quan_tri_vien SET notif_seen_at = ? WHERE ma_qtv = ?",
        (now_str, session.get("admin_id")),
    )
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


import modules.admin.home_content_routes  # noqa: E402,F401
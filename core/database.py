import os
import re
import sqlite3
from datetime import datetime
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash

load_dotenv()

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "leatal.db")
DATABASE_URL = (os.getenv("DATABASE_URL") or "").strip()

if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = "postgresql://" + DATABASE_URL[len("postgres://"):]

USE_POSTGRES = DATABASE_URL.startswith("postgresql://")

if USE_POSTGRES:
    import psycopg2
    import psycopg2.extras


# Bảng ánh xạ khóa chính tự tăng để hỗ trợ cur.lastrowid trên PostgreSQL
PK_MAP = {
    "nguoi_dung": "ma_nguoi_dung",
    "ma_xac_thuc": "ma_xac_thuc",
    "phien_dang_nhap": "ma_phien_dn",
    "phien_luyen_tap": "ma_phien",
    "danh_gia_phien": "ma_danh_gia",
    "ban_be": "ma_quan_he",
    "yeu_cau_ket_ban": "ma_loi_moi",
    "cuoc_tro_chuyen": "ma_cuoc_tro_chuyen",
    "tin_nhan": "ma_tin_nhan",
    "chan": "ma_chan",
    "quan_tri_vien": "ma_qtv",
    "nhat_ky_kiem_toan": "ma_nhat_ky",
    "bao_cao_vi_pham": "ma_bao_cao",
    "phieu_ho_tro": "ma_phieu",
    "khieu_nai_quan_tri": "ma_khieu_nai",
    "bai_tri_thuc": "ma_bai",
    "thong_bao": "ma_thong_bao",
}


class HybridRow(dict):
    """Hỗ trợ truy cập cả theo tên cột row['col'] lẫn chỉ số row[0] như sqlite3.Row."""

    def __init__(self, pairs):
        super().__init__(pairs)
        self._values = [v for _, v in pairs]

    def __getitem__(self, key):
        if isinstance(key, int):
            return self._values[key]
        return super().__getitem__(key)


def _translate_sql_for_pg(sql: str) -> str:
    s = sql.strip()
    if s.upper().startswith("PRAGMA"):
        return ""

    # Đổi AUTOINCREMENT -> SERIAL
    s = re.sub(
        r"INTEGER\s+PRIMARY\s+KEY\s+AUTOINCREMENT",
        "SERIAL PRIMARY KEY",
        s,
        flags=re.IGNORECASE,
    )

    # Đổi INSERT OR IGNORE -> INSERT ... ON CONFLICT DO NOTHING
    is_insert_ignore = bool(re.search(r"INSERT\s+OR\s+IGNORE\s+INTO", s, flags=re.IGNORECASE))
    if is_insert_ignore:
        s = re.sub(r"INSERT\s+OR\s+IGNORE\s+INTO", "INSERT INTO", s, flags=re.IGNORECASE)

    # Đổi placeholder ? -> %s (bỏ qua ? nằm trong chuỗi nháy đơn)
    out = []
    in_single_quote = False
    i = 0
    while i < len(s):
        ch = s[i]
        if ch == "'":
            if in_single_quote and i + 1 < len(s) and s[i + 1] == "'":
                out.append("''")
                i += 2
                continue
            in_single_quote = not in_single_quote
            out.append(ch)
        elif ch == "?" and not in_single_quote:
            out.append("%s")
        else:
            out.append(ch)
        i += 1
    s = "".join(out)

    if is_insert_ignore:
        s = s.rstrip(";") + " ON CONFLICT DO NOTHING"

    return s


class PgCursorWrapper:
    def __init__(self, raw_cursor):
        self._cur = raw_cursor
        self.lastrowid = None

    def _wrap_row(self, row):
        if row is None:
            return None
        cols = [desc[0] for desc in self._cur.description]
        return HybridRow(list(zip(cols, row)))

    def execute(self, sql, params=None):
        pg_sql = _translate_sql_for_pg(sql)
        if not pg_sql:
            return self

        self.lastrowid = None
        m = re.match(r"^\s*INSERT\s+INTO\s+([a-zA-Z0-9_]+)", pg_sql, flags=re.IGNORECASE)
        pk_col = PK_MAP.get(m.group(1).lower()) if m else None
        has_returning = bool(re.search(r"\bRETURNING\b", pg_sql, flags=re.IGNORECASE))
        has_conflict = bool(re.search(r"\bON\s+CONFLICT\b", pg_sql, flags=re.IGNORECASE))

        if pk_col and not has_returning and not has_conflict:
            pg_sql_ret = f"{pg_sql.rstrip(';')} RETURNING {pk_col}"
            try:
                if params is not None:
                    self._cur.execute(pg_sql_ret, tuple(params))
                else:
                    self._cur.execute(pg_sql_ret)
                ret = self._cur.fetchone()
                if ret:
                    self.lastrowid = ret[0]
                return self
            except Exception:
                self._cur.connection.rollback()

        if params is not None:
            self._cur.execute(pg_sql, tuple(params))
        else:
            self._cur.execute(pg_sql)
        return self

    def executemany(self, sql, seq_of_params):
        for p in seq_of_params:
            self.execute(sql, p)
        return self

    def executescript(self, script_sql):
        statements = [stmt.strip() for stmt in script_sql.split(";") if stmt.strip()]
        for stmt in statements:
            self.execute(stmt)
        return self

    def fetchone(self):
        return self._wrap_row(self._cur.fetchone())

    def fetchall(self):
        return [self._wrap_row(r) for r in self._cur.fetchall()]


class PgConnectionWrapper:
    def __init__(self, raw_conn):
        self._conn = raw_conn

    def cursor(self):
        return PgCursorWrapper(self._conn.cursor())

    def execute(self, sql, params=None):
        cur = self.cursor()
        cur.execute(sql, params)
        return cur

    def executemany(self, sql, seq_of_params):
        cur = self.cursor()
        cur.executemany(sql, seq_of_params)
        return cur

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        self._conn.close()


def get_db():
    if USE_POSTGRES:
        raw_conn = psycopg2.connect(DATABASE_URL)
        return PgConnectionWrapper(raw_conn)

    conn = sqlite3.connect(DB_PATH, timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout = 30000;")
    return conn


def _get_table_columns(cur, table_name: str) -> set:
    if USE_POSTGRES:
        rows = cur.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = ?",
            (table_name,),
        ).fetchall()
        return {r[0] for r in rows}
    rows = cur.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {r[1] for r in rows}


def init_db():
    conn = get_db()
    cur = conn.cursor()

    cur.executescript("""
    CREATE TABLE IF NOT EXISTS trinh_do (
        ma_trinh_do TEXT PRIMARY KEY,
        ten_trinh_do TEXT NOT NULL UNIQUE,
        thu_tu INTEGER NOT NULL UNIQUE,
        trang_thai TEXT NOT NULL DEFAULT 'Hiện'
    );

    CREATE TABLE IF NOT EXISTS muc_tieu (
        ma_muc_tieu TEXT PRIMARY KEY,
        ten_muc_tieu TEXT NOT NULL UNIQUE,
        trang_thai TEXT NOT NULL DEFAULT 'Hiện'
    );

    CREATE TABLE IF NOT EXISTS chu_de (
        ma_chu_de TEXT PRIMARY KEY,
        ten_tieng_anh TEXT NOT NULL,
        ten_tieng_viet TEXT NOT NULL,
        ma_trinh_do_tu TEXT NOT NULL,
        ma_trinh_do_den TEXT NOT NULL,
        trang_thai TEXT NOT NULL DEFAULT 'Hiện'
    );

    CREATE TABLE IF NOT EXISTS nhom_tuoi (
        ma_nhom_tuoi TEXT PRIMARY KEY,
        ten_nhom TEXT NOT NULL UNIQUE,
        tu_tuoi INTEGER NOT NULL,
        den_tuoi INTEGER,
        trang_thai TEXT NOT NULL DEFAULT 'Hiện'
    );

    CREATE TABLE IF NOT EXISTS nguoi_dung (
        ma_nguoi_dung INTEGER PRIMARY KEY AUTOINCREMENT,
        email TEXT NOT NULL,
        email_chuan_hoa TEXT NOT NULL UNIQUE,
        username TEXT UNIQUE,
        so_dien_thoai TEXT,
        mat_khau_da_bam TEXT,
        ten_hien_thi TEXT,
        gioi_tinh TEXT,
        ngay_sinh TEXT,
        ma_trinh_do TEXT,
        ma_trinh_do_muc_tieu TEXT,
        ma_muc_tieu TEXT,
        ma_quoc_gia TEXT,
        anh_dai_dien TEXT,
        anh_bia TEXT,
        gioi_thieu TEXT,
        ngon_ngu_giao_dien TEXT NOT NULL DEFAULT 'vi',
        trang_thai_tai_khoan TEXT NOT NULL DEFAULT 'Hoạt động',
        ngay_tao TEXT NOT NULL,
        ngay_yeu_cau_xoa TEXT
    );

    CREATE TABLE IF NOT EXISTS quan_tam (
        ma_nguoi_dung INTEGER NOT NULL,
        ma_chu_de TEXT NOT NULL,
        muc_do_uu_tien INTEGER NOT NULL DEFAULT 1,
        PRIMARY KEY (ma_nguoi_dung, ma_chu_de)
    );

    CREATE TABLE IF NOT EXISTS cai_dat_rieng_tu (
        ma_nguoi_dung INTEGER PRIMARY KEY,
        hien_anh_dai_dien INTEGER NOT NULL DEFAULT 1,
        hien_gioi_thieu INTEGER NOT NULL DEFAULT 1,
        hien_quoc_gia INTEGER NOT NULL DEFAULT 1,
        hien_nhom_tuoi INTEGER NOT NULL DEFAULT 1,
        hien_chu_de INTEGER NOT NULL DEFAULT 1,
        hien_trang_thai_truc_tuyen INTEGER NOT NULL DEFAULT 1,
        tb_cuoc_goi_ban_be INTEGER NOT NULL DEFAULT 1,
        tb_tin_nhan_moi INTEGER NOT NULL DEFAULT 1,
        tb_ket_qua_bao_cao INTEGER NOT NULL DEFAULT 1,
        tb_goi_y_ban_hoc INTEGER NOT NULL DEFAULT 1
    );

    CREATE TABLE IF NOT EXISTS ma_xac_thuc (
        ma_xac_thuc INTEGER PRIMARY KEY AUTOINCREMENT,
        ma_nguoi_dung INTEGER NOT NULL,
        loai_xac_thuc TEXT NOT NULL,
        ma_bam TEXT NOT NULL,
        email_moi TEXT,
        het_han TEXT NOT NULL,
        so_lan_sai INTEGER NOT NULL DEFAULT 0,
        thoi_diem_dung TEXT,
        ngay_tao TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS phien_dang_nhap (
        ma_phien_dn INTEGER PRIMARY KEY AUTOINCREMENT,
        ma_nguoi_dung INTEGER NOT NULL,
        thiet_bi TEXT NOT NULL,
        dia_chi TEXT NOT NULL,
        dang_hoat_dong INTEGER NOT NULL DEFAULT 1,
        thoi_diem TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS phien_luyen_tap (
        ma_phien INTEGER PRIMARY KEY AUTOINCREMENT,
        loai_phien TEXT NOT NULL,
        ma_chu_de TEXT,
        thoi_diem_bat_dau TEXT NOT NULL,
        thoi_diem_ket_noi TEXT,
        thoi_diem_ket_thuc TEXT,
        thoi_luong_giay INTEGER DEFAULT 0,
        ly_do_ket_thuc TEXT,
        trang_thai TEXT NOT NULL DEFAULT 'Đã kết thúc'
    );

    CREATE TABLE IF NOT EXISTS tham_gia (
        ma_phien INTEGER NOT NULL,
        ma_nguoi_dung INTEGER NOT NULL,
        vai_tro TEXT NOT NULL,
        PRIMARY KEY (ma_phien, ma_nguoi_dung)
    );

    CREATE TABLE IF NOT EXISTS danh_gia_phien (
        ma_danh_gia INTEGER PRIMARY KEY AUTOINCREMENT,
        ma_phien INTEGER NOT NULL,
        ma_nguoi_danh_gia INTEGER NOT NULL,
        ma_nguoi_duoc_danh_gia INTEGER NOT NULL,
        diem_sao INTEGER DEFAULT 5,
        nhan_xet TEXT,
        ngay_tao TEXT
    );

    CREATE TABLE IF NOT EXISTS ban_be (
        ma_quan_he INTEGER PRIMARY KEY AUTOINCREMENT,
        ma_nguoi_dung_a INTEGER NOT NULL,
        ma_nguoi_dung_b INTEGER NOT NULL,
        trang_thai TEXT NOT NULL DEFAULT 'Đang hoạt động'
    );

    CREATE TABLE IF NOT EXISTS tieu_chi_ghep (
        ma_nguoi_dung INTEGER PRIMARY KEY,
        trinh_do_chon TEXT DEFAULT '',
        ma_quoc_gia TEXT DEFAULT 'GLOBAL'
    );

    CREATE TABLE IF NOT EXISTS tieu_chi_nhom_tuoi (
        ma_nguoi_dung INTEGER NOT NULL,
        ma_nhom_tuoi TEXT NOT NULL,
        PRIMARY KEY (ma_nguoi_dung, ma_nhom_tuoi)
    );

    CREATE TABLE IF NOT EXISTS tieu_chi_chu_de (
        ma_nguoi_dung INTEGER NOT NULL,
        ma_chu_de TEXT NOT NULL,
        PRIMARY KEY (ma_nguoi_dung, ma_chu_de)
    );

    CREATE TABLE IF NOT EXISTS yeu_cau_ket_ban (
        ma_loi_moi INTEGER PRIMARY KEY AUTOINCREMENT,
        ma_nguoi_gui INTEGER NOT NULL,
        ma_nguoi_nhan INTEGER NOT NULL,
        loi_nhan_ngan TEXT,
        trang_thai TEXT NOT NULL DEFAULT 'Chờ phản hồi',
        ngay_gui TEXT NOT NULL,
        ngay_phan_hoi TEXT
    );

    CREATE TABLE IF NOT EXISTS cuoc_tro_chuyen (
        ma_cuoc_tro_chuyen INTEGER PRIMARY KEY AUTOINCREMENT,
        ma_quan_he INTEGER NOT NULL UNIQUE,
        ngay_tao TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS tin_nhan (
        ma_tin_nhan INTEGER PRIMARY KEY AUTOINCREMENT,
        ma_cuoc_tro_chuyen INTEGER NOT NULL,
        ma_nguoi_gui INTEGER NOT NULL,
        loai_tin_nhan TEXT NOT NULL DEFAULT 'Văn bản',
        noi_dung TEXT,
        duong_dan_tep TEXT,
        da_thu_hoi INTEGER NOT NULL DEFAULT 0,
        trang_thai TEXT DEFAULT 'Đã gửi',
        thoi_diem_xem TEXT,
        ngay_gui TEXT NOT NULL,
        thoi_gian_gui TEXT
    );

    CREATE TABLE IF NOT EXISTS phan_ung (
        ma_tin_nhan INTEGER NOT NULL,
        ma_nguoi_dung INTEGER NOT NULL,
        bieu_tuong_cam_xuc TEXT NOT NULL,
        PRIMARY KEY (ma_tin_nhan, ma_nguoi_dung)
    );

    CREATE TABLE IF NOT EXISTS cam_xuc_tin_nhan (
        ma_tin_nhan INTEGER NOT NULL,
        ma_nguoi_dung INTEGER NOT NULL,
        bieu_tuong TEXT NOT NULL,
        PRIMARY KEY (ma_tin_nhan, ma_nguoi_dung)
    );

    CREATE TABLE IF NOT EXISTS chan (
        ma_chan INTEGER PRIMARY KEY AUTOINCREMENT,
        ma_nguoi_chan INTEGER NOT NULL,
        ma_nguoi_bi_chan INTEGER NOT NULL,
        nguon_chan TEXT DEFAULT 'Từ phiên gọi 1-1',
        ngay_chan TEXT NOT NULL,
        ngay_bo_chan TEXT
    );

    -- ================= HỆ THỐNG QUẢN TRỊ & AN TOÀN =================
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
    );

    CREATE TABLE IF NOT EXISTS nhat_ky_kiem_toan (
        ma_nhat_ky INTEGER PRIMARY KEY AUTOINCREMENT,
        ma_qtv INTEGER,
        email_thuc_hien TEXT,
        hanh_dong TEXT NOT NULL,
        chi_tiet TEXT,
        ip_address TEXT,
        thoi_diem TEXT NOT NULL
    );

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
    );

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
    );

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
    );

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
    );

    CREATE TABLE IF NOT EXISTS bai_tri_thuc (
        ma_bai INTEGER PRIMARY KEY AUTOINCREMENT,
        tieu_de TEXT NOT NULL,
        danh_muc TEXT NOT NULL DEFAULT 'Hướng dẫn',
        noi_dung TEXT NOT NULL,
        trang_thai TEXT NOT NULL DEFAULT 'Đang hiển thị',
        nguoi_tao TEXT DEFAULT '',
        ngay_cap_nhat TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS quy_tac_kiem_duyet (
        ma_quy_tac TEXT PRIMARY KEY,
        ten_quy_tac TEXT NOT NULL,
        dieu_kien TEXT NOT NULL,
        hanh_dong TEXT NOT NULL,
        muc_do TEXT NOT NULL DEFAULT 'Tự động',
        dang_bat INTEGER NOT NULL DEFAULT 1
    );

    CREATE TABLE IF NOT EXISTS thong_bao (
        ma_thong_bao INTEGER PRIMARY KEY AUTOINCREMENT,
        ma_nguoi_nhan INTEGER NOT NULL,
        loai_thong_bao TEXT NOT NULL DEFAULT 'system',
        tieu_de TEXT NOT NULL,
        noi_dung TEXT,
        lien_ket TEXT DEFAULT '/',
        ma_doi_tuong INTEGER,
        da_doc INTEGER NOT NULL DEFAULT 0,
        ngay_tao TEXT NOT NULL
    );
    """)

    # Bổ sung cột mở rộng nếu bảng đã tồn tại từ phiên bản trước
    existing_cols = _get_table_columns(cur, "nguoi_dung")
    for col_name, col_type in {
        "username": "TEXT",
        "so_dien_thoai": "TEXT",
        "ma_trinh_do_muc_tieu": "TEXT",
        "anh_bia": "TEXT",
    }.items():
        if col_name not in existing_cols:
            cur.execute(f"ALTER TABLE nguoi_dung ADD COLUMN {col_name} {col_type}")

    privacy_cols = _get_table_columns(cur, "cai_dat_rieng_tu")
    for col_name in ("tb_cuoc_goi_ban_be", "tb_tin_nhan_moi", "tb_ket_qua_bao_cao", "tb_goi_y_ban_hoc"):
        if col_name not in privacy_cols:
            cur.execute(f"ALTER TABLE cai_dat_rieng_tu ADD COLUMN {col_name} INTEGER NOT NULL DEFAULT 1")

    msg_cols = _get_table_columns(cur, "tin_nhan")
    if "trang_thai" not in msg_cols:
        cur.execute("ALTER TABLE tin_nhan ADD COLUMN trang_thai TEXT DEFAULT 'Đã gửi'")
    if "thoi_gian_gui" not in msg_cols:
        cur.execute("ALTER TABLE tin_nhan ADD COLUMN thoi_gian_gui TEXT")
        cur.execute("UPDATE tin_nhan SET thoi_gian_gui = ngay_gui WHERE thoi_gian_gui IS NULL")

    session_cols = _get_table_columns(cur, "phien_luyen_tap")
    if "thoi_luong_giay" not in session_cols:
        cur.execute("ALTER TABLE phien_luyen_tap ADD COLUMN thoi_luong_giay INTEGER DEFAULT 0")

    chan_cols = _get_table_columns(cur, "chan")
    if "nguon_chan" not in chan_cols:
        cur.execute("ALTER TABLE chan ADD COLUMN nguon_chan TEXT DEFAULT 'Từ phiên gọi 1-1'")

    bc_cols = _get_table_columns(cur, "bao_cao_vi_pham")
    if "ma_nguoi_bi_bao_cao" not in bc_cols:
        cur.execute("ALTER TABLE bao_cao_vi_pham ADD COLUMN ma_nguoi_bi_bao_cao INTEGER")

    hc_cols = _get_table_columns(cur, "hang_cho_vi_pham")
    for col_name, col_def in (
        ("mod_de_xuat_id", "INTEGER"),
        ("ngay_xu_ly", "TEXT DEFAULT ''"),
    ):
        if col_name not in hc_cols:
            cur.execute(f"ALTER TABLE hang_cho_vi_pham ADD COLUMN {col_name} {col_def}")

    qtv_cols = _get_table_columns(cur, "quan_tri_vien")
    for col_name, col_def in (
        ("anh_dai_dien", "TEXT DEFAULT ''"),
        ("so_dien_thoai", "TEXT DEFAULT ''"),
        ("ghi_chu_noi_bo", "TEXT DEFAULT ''"),
        ("notif_seen_at", "TEXT DEFAULT ''"),
    ):
        if col_name not in qtv_cols:
            cur.execute(f"ALTER TABLE quan_tri_vien ADD COLUMN {col_name} {col_def}")

    kn_cols = _get_table_columns(cur, "khieu_nai_quan_tri")
    for col_name, col_def in (
        ("ma_phieu_goc", "INTEGER"),
        ("ma_nguoi_gui", "INTEGER"),
    ):
        if col_name not in kn_cols:
            cur.execute(f"ALTER TABLE khieu_nai_quan_tri ADD COLUMN {col_name} {col_def}")

    tb_cols = _get_table_columns(cur, "thong_bao")
    if "ma_doi_tuong" not in tb_cols:
        cur.execute("ALTER TABLE thong_bao ADD COLUMN ma_doi_tuong INTEGER")
    if "lien_ket" not in tb_cols:
        cur.execute("ALTER TABLE thong_bao ADD COLUMN lien_ket TEXT DEFAULT '/'")

    # Seed dữ liệu danh mục nền tảng
    levels = [
        ('A1', 'A1 - Sơ cấp', 1),
        ('A2', 'A2 - Tiền trung cấp', 2),
        ('B1', 'B1 - Trung cấp', 3),
        ('B2', 'B2 - Trung cao cấp', 4),
        ('C1', 'C1 - Cao cấp', 5),
        ('C2', 'C2 - Thành thạo', 6),
    ]
    cur.executemany("INSERT OR IGNORE INTO trinh_do VALUES (?, ?, ?, 'Hiện')", levels)

    goals = [
        ('GOAL-01', 'Giao tiếp tự nhiên, phản xạ tự tin'),
        ('GOAL-02', 'Tiếng Anh công việc & Phỏng vấn'),
        ('GOAL-03', 'Du học & Định cư'),
        ('GOAL-04', 'Luyện thi IELTS / TOEIC Speaking'),
    ]
    cur.executemany("INSERT OR IGNORE INTO muc_tieu VALUES (?, ?, 'Hiện')", goals)

    topics = [
        ('TOP-01', 'Daily Life', 'Cuộc sống hằng ngày', 'A1', 'C2'),
        ('TOP-02', 'Travel', 'Du lịch & Văn hóa', 'A1', 'C2'),
        ('TOP-03', 'Technology', 'Công nghệ & AI', 'A2', 'C2'),
        ('TOP-04', 'Interview', 'Phỏng vấn & Sự nghiệp', 'B1', 'C2'),
        ('TOP-05', 'Hobbies', 'Sở thích & Giải trí', 'A1', 'C2'),
        ('TOP-06', 'Education', 'Giáo dục & Học tập', 'A1', 'C2'),
        ('TOP-07', 'Culture', 'Văn hóa & Xã hội', 'A1', 'C2'),
    ]
    cur.executemany("INSERT OR IGNORE INTO chu_de VALUES (?, ?, ?, ?, ?, 'Hiện')", topics)

    age_groups = [
        ('AGE-ALL', 'Tất cả nhóm tuổi', 18, None),
        ('AGE-18-24', '18 - 24 tuổi', 18, 24),
        ('AGE-25-34', '25 - 34 tuổi', 25, 34),
        ('AGE-35', '35+ tuổi', 35, None),
    ]
    cur.executemany("INSERT OR IGNORE INTO nhom_tuoi VALUES (?, ?, ?, ?, 'Hiện')", age_groups)

    # Seed 4 tài khoản quản trị mặc định
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    default_admins = [
        ("admin@leatal.vn", "Minh Anh (Admin)", "Admin@123", "Super Admin"),
        ("mod@leatal.vn", "Thu Hà (Moderator)", "Mod@123", "Moderator"),
        ("analyst@leatal.vn", "Hoàng Nam (Analyst)", "Analyst@123", "Data Analyst"),
        ("supporter@leatal.vn", "Lan Phương (Supporter)", "Supporter@123", "Supporter"),
    ]
    for email, name, raw_pw, role in default_admins:
        exists = cur.execute(
            "SELECT 1 FROM quan_tri_vien WHERE LOWER(email) = ?",
            (email,),
        ).fetchone()
        if not exists:
            cur.execute(
                """
                INSERT INTO quan_tri_vien (email, ten_hien_thi, mat_khau_da_bam, vai_tro, trang_thai, ngay_tao)
                VALUES (?, ?, ?, ?, 'Hoạt động', ?)
                """,
                (email, name, generate_password_hash(raw_pw), role, now_str),
            )

    # Seed 4 quy tắc kiểm duyệt tự động R1-R4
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
        if not cur.execute("SELECT 1 FROM quy_tac_kiem_duyet WHERE ma_quy_tac = ?", (r[0],)).fetchone():
            cur.execute(
                "INSERT INTO quy_tac_kiem_duyet (ma_quy_tac, ten_quy_tac, dieu_kien, hanh_dong, muc_do, dang_bat) VALUES (?, ?, ?, ?, ?, ?)",
                r,
            )

    conn.commit()
    conn.close()
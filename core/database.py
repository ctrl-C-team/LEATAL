import os
import re
import sqlite3
from datetime import datetime, timedelta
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
    "yeu_cau_ho_tro": "ma_yeu_cau",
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
        ngay_chan TEXT NOT NULL,
        ngay_bo_chan TEXT
    );
    """)

    # Bổ sung cột mở rộng nếu bảng đã tồn tại từ phiên bản trước
    existing_cols = _get_table_columns(cur, "nguoi_dung")
    extra_cols = {
        "username": "TEXT",
        "so_dien_thoai": "TEXT",
        "ma_trinh_do_muc_tieu": "TEXT",
        "anh_bia": "TEXT"
    }
    for col_name, col_type in extra_cols.items():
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

    cur.execute("SELECT COUNT(*) FROM nguoi_dung")
    if cur.fetchone()[0] == 0:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cur.execute("""
            INSERT INTO nguoi_dung (
                email, email_chuan_hoa, username, so_dien_thoai, mat_khau_da_bam,
                ten_hien_thi, gioi_tinh, ngay_sinh, ma_trinh_do, ma_trinh_do_muc_tieu,
                ma_muc_tieu, ma_quoc_gia, gioi_thieu, trang_thai_tai_khoan, ngay_tao
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Hoạt động', ?)
        """, (
            'duc.nm3120@student.ued.udn.vn', 'duc.nm3120@student.ued.udn.vn',
            'hiatedn', '098****321', generate_password_hash('12345678'),
            'Nguyễn Minh Đức', 'Nam', '2004-10-12', 'B1', 'B2',
            'GOAL-01', 'VN',
            'Sinh viên khoa Toán - Tin, thích luyện nói tiếng Anh giao tiếp hàng ngày và chia sẻ kinh nghiệm học tập. Rất vui được kết nối!',
            '10/2026'
        ))
        u1 = cur.lastrowid
        cur.execute("INSERT INTO cai_dat_rieng_tu (ma_nguoi_dung) VALUES (?)", (u1,))
        for idx, tid in enumerate(['TOP-01', 'TOP-02', 'TOP-03', 'TOP-04', 'TOP-05', 'TOP-06'], 1):
            cur.execute("INSERT INTO quan_tam VALUES (?, ?, ?)", (u1, tid, idx))

        cur.executemany("""
            INSERT INTO phien_dang_nhap (ma_nguoi_dung, thiet_bi, dia_chi, dang_hoat_dong, thoi_diem)
            VALUES (?, ?, ?, ?, ?)
        """, [
            (u1, 'Chrome trên Windows', 'Đà Nẵng, Việt Nam', 1, 'Đang hoạt động'),
            (u1, 'Mobile Safari trên iPhone', 'Đà Nẵng, Việt Nam', 0, '12/11/2026')
        ])

        partners = [
            ('hoangnam@leatal.vn', 'Hoàng Nam', 'B1', 'VN', True, 'Ghép cặp', 'TOP-03', 3, 18, 42, 'Kết thúc chủ động'),
            ('thuytrang@leatal.vn', 'Thùy Trang', 'B2', 'VN', True, 'Gọi bạn bè', 'TOP-04', 26, 25, 10, 'Kết thúc chủ động'),
            ('alex@leatal.vn', 'Alex Nguyen', 'C1', 'AU', False, 'Ghép cặp', 'TOP-02', 48, 12, 15, 'Next'),
            ('linhchi@leatal.vn', 'Linh Chi', 'A2', 'VN', False, 'Ghép cặp', 'TOP-01', 96, 8, 5, 'Kết thúc chủ động'),
            ('minhtuan@leatal.vn', 'Minh Tuấn', 'B1', 'VN', True, 'Gọi bạn bè', 'TOP-05', 140, 31, 20, 'Kết thúc chủ động'),
        ]
        for em, name, lvl, nat, is_friend, ltype, tid, hrs_ago, mins, secs, reason in partners:
            cur.execute("""
                INSERT INTO nguoi_dung (email, email_chuan_hoa, mat_khau_da_bam, ten_hien_thi, gioi_tinh, ngay_sinh, ma_trinh_do, ma_muc_tieu, ma_quoc_gia, trang_thai_tai_khoan, ngay_tao)
                VALUES (?, ?, ?, ?, 'Nam', '2003-01-01', ?, 'GOAL-01', ?, 'Hoạt động', ?)
            """, (em, em, generate_password_hash('12345678'), name, lvl, nat, now))
            pid = cur.lastrowid
            cur.execute("INSERT INTO cai_dat_rieng_tu (ma_nguoi_dung) VALUES (?)", (pid,))
            if is_friend:
                cur.execute("INSERT INTO ban_be (ma_nguoi_dung_a, ma_nguoi_dung_b) VALUES (?, ?)", (min(u1, pid), max(u1, pid)))
                rel_id = cur.lastrowid
                cur.execute("INSERT INTO cuoc_tro_chuyen (ma_quan_he, ngay_tao) VALUES (?, ?)", (rel_id, now))

            t_start = (datetime.now() - timedelta(hours=hrs_ago)).strftime("%Y-%m-%d %H:%M:%S")
            t_end = (datetime.now() - timedelta(hours=hrs_ago) + timedelta(minutes=mins, seconds=secs)).strftime("%Y-%m-%d %H:%M:%S")
            cur.execute("""
                INSERT INTO phien_luyen_tap (loai_phien, ma_chu_de, thoi_diem_bat_dau, thoi_diem_ket_noi, thoi_diem_ket_thuc, ly_do_ket_thuc)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (ltype, tid, t_start, t_start, t_end, reason))
            sid = cur.lastrowid
            cur.executemany("INSERT INTO tham_gia VALUES (?, ?, ?)", [(sid, u1, 'Được ghép'), (sid, pid, 'Được ghép')])

    conn.commit()
    conn.close()
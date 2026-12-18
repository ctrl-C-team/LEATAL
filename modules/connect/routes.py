from datetime import datetime, timedelta
from functools import wraps
from flask import Blueprint, render_template, request, redirect, url_for, session, jsonify
from core.database import get_db
from core.time_utils import format_chat_time_fields, parse_utc_dt, utc_now, utc_now_iso

connect_bp = Blueprint("connect", __name__, url_prefix="/connect")


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("account.login"))
        return f(*args, **kwargs)
    return decorated


def insert_ignore(conn, table, cols, values):
    placeholders = ", ".join(["?"] * len(values))
    cols_sql = ", ".join(cols)
    try:
        conn.execute(
            f"INSERT INTO {table} ({cols_sql}) VALUES ({placeholders}) ON CONFLICT DO NOTHING",
            values,
        )
    except Exception:
        conn.execute(
            f"INSERT OR IGNORE INTO {table} ({cols_sql}) VALUES ({placeholders})",
            values,
        )


def ensure_connect_schema(conn):
    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS han_che_ban_be (
                ma_nguoi_han_che INTEGER NOT NULL,
                ma_nguoi_bi_han_che INTEGER NOT NULL,
                ngay_tao TEXT NOT NULL,
                PRIMARY KEY (ma_nguoi_han_che, ma_nguoi_bi_han_che)
            )
        """)
    except Exception:
        pass

    try:
        rows = conn.execute("PRAGMA table_info(tin_nhan)").fetchall()
        cols = [r[1] for r in rows] if rows else []
    except Exception:
        cols = []

    if cols:
        if "trang_thai" not in cols:
            conn.execute("ALTER TABLE tin_nhan ADD COLUMN trang_thai TEXT DEFAULT 'Đã gửi'")
        if "ngay_gui" not in cols:
            conn.execute("ALTER TABLE tin_nhan ADD COLUMN ngay_gui TEXT")
        if "thoi_gian_gui" not in cols:
            conn.execute("ALTER TABLE tin_nhan ADD COLUMN thoi_gian_gui TEXT")

    try:
        conn.execute("""
            UPDATE tin_nhan
            SET thoi_gian_gui = COALESCE(thoi_gian_gui, ngay_gui),
                ngay_gui = COALESCE(ngay_gui, thoi_gian_gui)
            WHERE thoi_gian_gui IS NULL OR ngay_gui IS NULL
        """)
    except Exception:
        pass

    conn.execute("""
        CREATE TABLE IF NOT EXISTS cam_xuc_tin_nhan (
            ma_tin_nhan INTEGER NOT NULL,
            ma_nguoi_dung INTEGER NOT NULL,
            bieu_tuong TEXT NOT NULL,
            PRIMARY KEY (ma_tin_nhan, ma_nguoi_dung)
        )
    """)
    conn.commit()


def create_notification(
    conn,
    receiver_id,
    tieu_de,
    noi_dung,
    loai_thong_bao="info",
    lien_ket=None,
    ma_doi_tuong=None,
    dedupe_seconds=60,
):
    """Ghi thông báo mới đúng schema bảng thong_bao, có chống spam lặp lại."""
    if not receiver_id:
        return

    now_dt = utc_now()
    now_str = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    link = lien_ket or url_for("connect.friends", tab="received")

    try:
        if loai_thong_bao == "friend_request" and ma_doi_tuong:
            existing_unread = conn.execute(
                """
                SELECT ma_thong_bao FROM thong_bao
                WHERE ma_nguoi_nhan = ?
                  AND loai_thong_bao = 'friend_request'
                  AND ma_doi_tuong = ?
                  AND da_doc = 0
                ORDER BY ma_thong_bao DESC
                LIMIT 1
                """,
                (receiver_id, ma_doi_tuong),
            ).fetchone()
            if existing_unread:
                conn.execute(
                    """
                    UPDATE thong_bao
                    SET tieu_de = ?, noi_dung = ?, lien_ket = ?, ngay_tao = ?
                    WHERE ma_thong_bao = ?
                    """,
                    (tieu_de, noi_dung, link, now_str, existing_unread["ma_thong_bao"]),
                )
                return

        if dedupe_seconds and ma_doi_tuong:
            cutoff_str = (now_dt - timedelta(seconds=int(dedupe_seconds))).strftime("%Y-%m-%dT%H:%M:%SZ")
            recent = conn.execute(
                """
                SELECT ma_thong_bao FROM thong_bao
                WHERE ma_nguoi_nhan = ?
                  AND loai_thong_bao = ?
                  AND ma_doi_tuong = ?
                  AND tieu_de = ?
                  AND ngay_tao >= ?
                ORDER BY ma_thong_bao DESC
                LIMIT 1
                """,
                (receiver_id, loai_thong_bao, ma_doi_tuong, tieu_de, cutoff_str),
            ).fetchone()
            if recent:
                return

        conn.execute(
            """
            INSERT INTO thong_bao (
                ma_nguoi_nhan, loai_thong_bao, tieu_de, noi_dung,
                lien_ket, ma_doi_tuong, da_doc, ngay_tao
            )
            VALUES (?, ?, ?, ?, ?, ?, 0, ?)
            """,
            (receiver_id, loai_thong_bao, tieu_de, noi_dung, link, ma_doi_tuong, now_str),
        )
    except Exception:
        pass


def ensure_chat_schema(conn):
    ensure_connect_schema(conn)


def _online_expr_for_viewer(viewer_id, target_col="u.ma_nguoi_dung"):
    """Ẩn trạng thái online nếu chủ tài khoản đang hạn chế người xem hiện tại."""
    return f"""
        CASE
            WHEN EXISTS (
                SELECT 1 FROM han_che_ban_be hc
                WHERE hc.ma_nguoi_han_che = {target_col}
                  AND hc.ma_nguoi_bi_han_che = ?
            ) THEN 0
            ELSE COALESCE(c.hien_trang_thai_truc_tuyen, 1)
        END
    """


@connect_bp.route("/lobby", methods=["GET", "POST"])
@login_required
def lobby():
    uid = session["user_id"]
    conn = get_db()
    ensure_connect_schema(conn)
    user = conn.execute("SELECT * FROM nguoi_dung WHERE ma_nguoi_dung = ?", (uid,)).fetchone()

    # Lưu tiêu chí tìm đối tác (KN-01-01)
    if request.method == "POST":
        action = request.form.get("action")
        if action == "save_criteria":
            levels = request.form.getlist("levels")
            topics = request.form.getlist("topics")
            age_group = request.form.get("age_group", "AGE-18-24")
            region = request.form.get("region", "GLOBAL")

            levels_str = ",".join(levels)
            conn.execute("""
                INSERT INTO tieu_chi_ghep (ma_nguoi_dung, trinh_do_chon, ma_quoc_gia)
                VALUES (?, ?, ?)
                ON CONFLICT(ma_nguoi_dung) DO UPDATE SET
                    trinh_do_chon = excluded.trinh_do_chon,
                    ma_quoc_gia = excluded.ma_quoc_gia
            """, (uid, levels_str, region))

            conn.execute("DELETE FROM tieu_chi_chu_de WHERE ma_nguoi_dung = ?", (uid,))
            for tid in topics:
                insert_ignore(conn, "tieu_chi_chu_de", ["ma_nguoi_dung", "ma_chu_de"], [uid, tid])

            conn.execute("DELETE FROM tieu_chi_nhom_tuoi WHERE ma_nguoi_dung = ?", (uid,))
            if age_group and age_group != "AGE-ALL":
                insert_ignore(conn, "tieu_chi_nhom_tuoi", ["ma_nguoi_dung", "ma_nhom_tuoi"], [uid, age_group])

            conn.commit()
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                conn.close()
                return jsonify({"ok": True})

    # Nạp tiêu chí đã lưu
    criteria = conn.execute("SELECT * FROM tieu_chi_ghep WHERE ma_nguoi_dung = ?", (uid,)).fetchone()
    selected_levels = criteria["trinh_do_chon"].split(",") if (criteria and criteria["trinh_do_chon"]) else ["B1", "B2"]
    selected_region = criteria["ma_quoc_gia"] if criteria else "GLOBAL"

    saved_topics = [r["ma_chu_de"] for r in conn.execute("SELECT ma_chu_de FROM tieu_chi_chu_de WHERE ma_nguoi_dung = ?", (uid,)).fetchall()]
    if not saved_topics:
        saved_topics = ["TOP-01", "TOP-03"]

    saved_age = conn.execute("SELECT ma_nhom_tuoi FROM tieu_chi_nhom_tuoi WHERE ma_nguoi_dung = ?", (uid,)).fetchone()
    selected_age = saved_age["ma_nhom_tuoi"] if saved_age else "AGE-18-24"

    all_levels = conn.execute("SELECT * FROM trinh_do WHERE trang_thai = 'Hiện' ORDER BY thu_tu").fetchall()
    all_topics = conn.execute("SELECT * FROM chu_de WHERE trang_thai = 'Hiện'").fetchall()
    all_ages = conn.execute("SELECT * FROM nhom_tuoi WHERE trang_thai = 'Hiện'").fetchall()

    online_expr = _online_expr_for_viewer(uid, "u.ma_nguoi_dung")
    friends = conn.execute(f"""
        SELECT u.ma_nguoi_dung, u.ten_hien_thi, u.ma_trinh_do, u.anh_dai_dien,
               {online_expr} AS is_online
        FROM ban_be b
        JOIN nguoi_dung u ON u.ma_nguoi_dung = CASE
            WHEN b.ma_nguoi_dung_a = ? THEN b.ma_nguoi_dung_b
            ELSE b.ma_nguoi_dung_a
        END
        LEFT JOIN cai_dat_rieng_tu c ON c.ma_nguoi_dung = u.ma_nguoi_dung
        WHERE (b.ma_nguoi_dung_a = ? OR b.ma_nguoi_dung_b = ?)
          AND b.trang_thai = 'Đang hoạt động'
          AND u.trang_thai_tai_khoan = 'Hoạt động'
          AND u.ma_nguoi_dung NOT IN (
              SELECT ma_nguoi_bi_chan FROM chan WHERE ma_nguoi_chan = ? AND ngay_bo_chan IS NULL
              UNION
              SELECT ma_nguoi_chan FROM chan WHERE ma_nguoi_bi_chan = ? AND ngay_bo_chan IS NULL
          )
        ORDER BY u.ma_nguoi_dung ASC
    """, (uid, uid, uid, uid, uid, uid)).fetchall()

    ready_row = conn.execute("""
        SELECT COUNT(*) AS cnt FROM nguoi_dung
        WHERE ma_nguoi_dung != ?
          AND trang_thai_tai_khoan = 'Hoạt động'
          AND ma_nguoi_dung NOT IN (
              SELECT ma_nguoi_bi_chan FROM chan WHERE ma_nguoi_chan = ? AND ngay_bo_chan IS NULL
              UNION
              SELECT ma_nguoi_chan FROM chan WHERE ma_nguoi_bi_chan = ? AND ngay_bo_chan IS NULL
          )
    """, (uid, uid, uid)).fetchone()
    ready_count = ready_row["cnt"] if ready_row else 0

    conn.close()
    return render_template(
        "connect/lobby.html",
        user=user,
        all_levels=all_levels,
        all_topics=all_topics,
        all_ages=all_ages,
        selected_levels=selected_levels,
        selected_topics=saved_topics,
        selected_age=selected_age,
        selected_region=selected_region,
        friends=friends,
        ready_count=ready_count,
    )


@connect_bp.route("/api/match", methods=["POST"])
@login_required
def api_match():
    uid = session["user_id"]
    conn = get_db()
    ensure_connect_schema(conn)
    data = request.get_json(silent=True) or {}
    topics = data.get("topics") or ["TOP-01"]
    chosen_topic = topics[0]

    candidate = conn.execute("""
        SELECT ma_nguoi_dung, ten_hien_thi, ma_trinh_do, ma_quoc_gia
        FROM nguoi_dung
        WHERE ma_nguoi_dung != ?
          AND trang_thai_tai_khoan = 'Hoạt động'
          AND ma_nguoi_dung NOT IN (
              SELECT ma_nguoi_bi_chan FROM chan WHERE ma_nguoi_chan = ? AND ngay_bo_chan IS NULL
              UNION
              SELECT ma_nguoi_chan FROM chan WHERE ma_nguoi_bi_chan = ? AND ngay_bo_chan IS NULL
          )
        ORDER BY RANDOM()
        LIMIT 1
    """, (uid, uid, uid)).fetchone()

    if not candidate:
        conn.close()
        return jsonify({"matched": False})

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO phien_luyen_tap (loai_phien, ma_chu_de, thoi_diem_bat_dau, thoi_diem_ket_noi, trang_thai)
        VALUES ('Ghép cặp', ?, ?, ?, 'Đang gọi')
        RETURNING ma_phien
    """, (chosen_topic, now_str, now_str))
    row_s = cur.fetchone()
    session_id = row_s[0] if row_s else cur.lastrowid
    cur.executemany("INSERT INTO tham_gia VALUES (?, ?, ?)", [
        (session_id, uid, "Được ghép"),
        (session_id, candidate["ma_nguoi_dung"], "Được ghép")
    ])
    conn.commit()
    conn.close()

    return jsonify({
        "matched": True,
        "session_id": session_id,
        "partner_name": candidate["ten_hien_thi"] or "Bạn học LEATAL",
        "partner_level": candidate["ma_trinh_do"] or "B1",
        "topic": chosen_topic
    })


@connect_bp.route("/friends", methods=["GET", "POST"])
@login_required
def friends():
    uid = session["user_id"]
    conn = get_db()
    ensure_connect_schema(conn)
    user = conn.execute("SELECT * FROM nguoi_dung WHERE ma_nguoi_dung = ?", (uid,)).fetchone()
    my_name = (user["ten_hien_thi"] or user["username"] or "Một người học") if user else "Một người học"
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cur = conn.cursor()

    if request.method == "POST":
        action = request.form.get("action")
        if action == "accept_request":
            req_id = request.form.get("req_id")
            req = conn.execute("SELECT * FROM yeu_cau_ket_ban WHERE ma_loi_moi = ? AND ma_nguoi_nhan = ?", (req_id, uid)).fetchone()
            if req and req["trang_thai"] == "Chờ phản hồi":
                conn.execute("UPDATE yeu_cau_ket_ban SET trang_thai = 'Chấp nhận', ngay_phan_hoi = ? WHERE ma_loi_moi = ?", (now_str, req_id))
                ua, ub = min(uid, req["ma_nguoi_gui"]), max(uid, req["ma_nguoi_gui"])
                existing = conn.execute("SELECT * FROM ban_be WHERE ma_nguoi_dung_a = ? AND ma_nguoi_dung_b = ?", (ua, ub)).fetchone()
                if existing:
                    conn.execute("UPDATE ban_be SET trang_thai = 'Đang hoạt động' WHERE ma_quan_he = ?", (existing["ma_quan_he"],))
                    rel_id = existing["ma_quan_he"]
                else:
                    cur.execute(
                        "INSERT INTO ban_be (ma_nguoi_dung_a, ma_nguoi_dung_b, trang_thai) VALUES (?, ?, 'Đang hoạt động') RETURNING ma_quan_he",
                        (ua, ub)
                    )
                    ins_r = cur.fetchone()
                    rel_id = ins_r[0] if ins_r else cur.lastrowid
                if rel_id:
                    insert_ignore(conn, "cuoc_tro_chuyen", ["ma_quan_he", "ngay_tao"], [rel_id, now_str])

                create_notification(
                    conn,
                    req["ma_nguoi_gui"],
                    f"{my_name} đã chấp nhận lời mời kết bạn",
                    "Giờ hai bạn có thể nhắn tin và gọi luyện nói 1-1 cùng nhau!",
                    loai_thong_bao="friend_accept",
                    lien_ket=url_for("connect.friends", tab="all"),
                    ma_doi_tuong=uid,
                )
                conn.commit()

        elif action == "reject_request":
            req_id = request.form.get("req_id")
            conn.execute("UPDATE yeu_cau_ket_ban SET trang_thai = 'Từ chối', ngay_phan_hoi = ? WHERE ma_loi_moi = ? AND ma_nguoi_nhan = ?", (now_str, req_id, uid))
            conn.commit()

        elif action == "cancel_sent_request":
            req_id = request.form.get("req_id")
            conn.execute("UPDATE yeu_cau_ket_ban SET trang_thai = 'Thu hồi', ngay_phan_hoi = ? WHERE ma_loi_moi = ? AND ma_nguoi_gui = ?", (now_str, req_id, uid))
            conn.commit()

        elif action == "send_request":
            target_id = int(request.form.get("target_id") or 0)
            note = (request.form.get("note") or "")[:100]
            if target_id and target_id != uid:
                blocked = conn.execute("""
                    SELECT 1 FROM chan
                    WHERE ((ma_nguoi_chan = ? AND ma_nguoi_bi_chan = ?) OR (ma_nguoi_chan = ? AND ma_nguoi_bi_chan = ?))
                      AND ngay_bo_chan IS NULL
                    LIMIT 1
                """, (uid, target_id, target_id, uid)).fetchone()
                if blocked:
                    conn.close()
                    return redirect(url_for("connect.friends", tab=request.args.get("tab", "all"), q=request.args.get("q", "")))

                rev = conn.execute("""
                    SELECT * FROM yeu_cau_ket_ban
                    WHERE ma_nguoi_gui = ? AND ma_nguoi_nhan = ? AND trang_thai = 'Chờ phản hồi'
                """, (target_id, uid)).fetchone()
                if rev:
                    conn.execute("UPDATE yeu_cau_ket_ban SET trang_thai = 'Chấp nhận', ngay_phan_hoi = ? WHERE ma_loi_moi = ?", (now_str, rev["ma_loi_moi"]))
                    ua, ub = min(uid, target_id), max(uid, target_id)
                    existing = conn.execute("SELECT * FROM ban_be WHERE ma_nguoi_dung_a = ? AND ma_nguoi_dung_b = ?", (ua, ub)).fetchone()
                    if existing:
                        conn.execute("UPDATE ban_be SET trang_thai = 'Đang hoạt động' WHERE ma_quan_he = ?", (existing["ma_quan_he"],))
                        rel_id = existing["ma_quan_he"]
                    else:
                        cur.execute(
                            "INSERT INTO ban_be (ma_nguoi_dung_a, ma_nguoi_dung_b, trang_thai) VALUES (?, ?, 'Đang hoạt động') RETURNING ma_quan_he",
                            (ua, ub)
                        )
                        ins_r = cur.fetchone()
                        rel_id = ins_r[0] if ins_r else cur.lastrowid
                    if rel_id:
                        insert_ignore(conn, "cuoc_tro_chuyen", ["ma_quan_he", "ngay_tao"], [rel_id, now_str])
                    create_notification(
                        conn,
                        target_id,
                        f"{my_name} đã chấp nhận lời mời kết bạn",
                        "Giờ hai bạn có thể nhắn tin và gọi luyện nói 1-1 cùng nhau!",
                        loai_thong_bao="friend_accept",
                        lien_ket=url_for("connect.friends", tab="all"),
                        ma_doi_tuong=uid,
                    )
                else:
                    dup = conn.execute("""
                        SELECT 1 FROM yeu_cau_ket_ban
                        WHERE ma_nguoi_gui = ? AND ma_nguoi_nhan = ? AND trang_thai = 'Chờ phản hồi'
                    """, (uid, target_id)).fetchone()
                    if not dup:
                        conn.execute("""
                            INSERT INTO yeu_cau_ket_ban (ma_nguoi_gui, ma_nguoi_nhan, loi_nhan_ngan, trang_thai, ngay_gui)
                            VALUES (?, ?, ?, 'Chờ phản hồi', ?)
                        """, (uid, target_id, note, now_str))
                        create_notification(
                            conn,
                            target_id,
                            f"{my_name} đã gửi lời mời kết bạn",
                            note or "Hãy vào mục Bạn học để xem và phản hồi lời mời.",
                            loai_thong_bao="friend_request",
                            lien_ket=url_for("connect.friends", tab="received"),
                            ma_doi_tuong=uid,
                        )
                conn.commit()

        elif action == "unfriend":
            friend_id = int(request.form.get("friend_id") or 0)
            if friend_id:
                ua, ub = min(uid, friend_id), max(uid, friend_id)
                conn.execute("UPDATE ban_be SET trang_thai = 'Đã hủy' WHERE ma_nguoi_dung_a = ? AND ma_nguoi_dung_b = ?", (ua, ub))
                conn.commit()

        elif action == "block_user":
            target_id = int(request.form.get("target_id") or 0)
            if target_id and target_id != uid:
                ua, ub = min(uid, target_id), max(uid, target_id)
                # 1. Tự động hủy kết bạn nếu đang là bạn
                conn.execute("UPDATE ban_be SET trang_thai = 'Đã hủy' WHERE ma_nguoi_dung_a = ? AND ma_nguoi_dung_b = ?", (ua, ub))
                # 2. Thu hồi/đóng các lời mời kết bạn đang chờ giữa hai bên
                conn.execute("""
                    UPDATE yeu_cau_ket_ban
                    SET trang_thai = 'Đã hủy', ngay_phan_hoi = ?
                    WHERE trang_thai = 'Chờ phản hồi'
                      AND ((ma_nguoi_gui = ? AND ma_nguoi_nhan = ?) OR (ma_nguoi_gui = ? AND ma_nguoi_nhan = ?))
                """, (now_str, uid, target_id, target_id, uid))
                # 3. Xóa hạn chế cũ nếu có và ghi vào bảng chan
                conn.execute("DELETE FROM han_che_ban_be WHERE ma_nguoi_han_che = ? AND ma_nguoi_bi_han_che = ?", (uid, target_id))
                active_block = conn.execute(
                    "SELECT 1 FROM chan WHERE ma_nguoi_chan = ? AND ma_nguoi_bi_chan = ? AND ngay_bo_chan IS NULL LIMIT 1",
                    (uid, target_id)
                ).fetchone()
                if not active_block:
                    conn.execute(
                        "INSERT INTO chan (ma_nguoi_chan, ma_nguoi_bi_chan, ngay_chan) VALUES (?, ?, ?)",
                        (uid, target_id, now_str)
                    )
                conn.commit()

        elif action == "toggle_restrict":
            target_id = int(request.form.get("friend_id") or request.form.get("target_id") or 0)
            if target_id and target_id != uid:
                exists_r = conn.execute(
                    "SELECT 1 FROM han_che_ban_be WHERE ma_nguoi_han_che = ? AND ma_nguoi_bi_han_che = ?",
                    (uid, target_id)
                ).fetchone()
                if exists_r:
                    conn.execute(
                        "DELETE FROM han_che_ban_be WHERE ma_nguoi_han_che = ? AND ma_nguoi_bi_han_che = ?",
                        (uid, target_id)
                    )
                else:
                    insert_ignore(
                        conn,
                        "han_che_ban_be",
                        ["ma_nguoi_han_che", "ma_nguoi_bi_han_che", "ngay_tao"],
                        [uid, target_id, now_str]
                    )
                conn.commit()

        return redirect(url_for("connect.friends", tab=request.args.get("tab", "all"), q=request.args.get("q", "")))

    tab = request.args.get("tab", "all")
    q = (request.args.get("q") or "").strip()

    restricted_ids = {
        r["ma_nguoi_bi_han_che"]
        for r in conn.execute("SELECT ma_nguoi_bi_han_che FROM han_che_ban_be WHERE ma_nguoi_han_che = ?", (uid,)).fetchall()
    }

    received_reqs = conn.execute("""
        SELECT y.*, u.ten_hien_thi, u.username, u.ma_trinh_do, u.anh_dai_dien
        FROM yeu_cau_ket_ban y
        JOIN nguoi_dung u ON u.ma_nguoi_dung = y.ma_nguoi_gui
        WHERE y.ma_nguoi_nhan = ?
          AND y.trang_thai = 'Chờ phản hồi'
          AND y.ma_nguoi_gui NOT IN (
              SELECT ma_nguoi_bi_chan FROM chan WHERE ma_nguoi_chan = ? AND ngay_bo_chan IS NULL
              UNION
              SELECT ma_nguoi_chan FROM chan WHERE ma_nguoi_bi_chan = ? AND ngay_bo_chan IS NULL
          )
        ORDER BY y.ma_loi_moi DESC
    """, (uid, uid, uid)).fetchall()

    sent_reqs = conn.execute("""
        SELECT y.*, u.ten_hien_thi, u.username, u.ma_trinh_do, u.anh_dai_dien
        FROM yeu_cau_ket_ban y
        JOIN nguoi_dung u ON u.ma_nguoi_dung = y.ma_nguoi_nhan
        WHERE y.ma_nguoi_gui = ?
          AND y.trang_thai = 'Chờ phản hồi'
          AND y.ma_nguoi_nhan NOT IN (
              SELECT ma_nguoi_bi_chan FROM chan WHERE ma_nguoi_chan = ? AND ngay_bo_chan IS NULL
              UNION
              SELECT ma_nguoi_chan FROM chan WHERE ma_nguoi_bi_chan = ? AND ngay_bo_chan IS NULL
          )
        ORDER BY y.ma_loi_moi DESC
    """, (uid, uid, uid)).fetchall()

    online_expr = _online_expr_for_viewer(uid, "u.ma_nguoi_dung")
    friends_rows = conn.execute(f"""
        SELECT u.ma_nguoi_dung, u.ten_hien_thi, u.username, u.ma_trinh_do, u.ma_quoc_gia, u.anh_dai_dien,
               m.ten_muc_tieu,
               {online_expr} AS is_online
        FROM ban_be b
        JOIN nguoi_dung u ON u.ma_nguoi_dung = CASE
            WHEN b.ma_nguoi_dung_a = ? THEN b.ma_nguoi_dung_b
            ELSE b.ma_nguoi_dung_a
        END
        LEFT JOIN muc_tieu m ON m.ma_muc_tieu = u.ma_muc_tieu
        LEFT JOIN cai_dat_rieng_tu c ON c.ma_nguoi_dung = u.ma_nguoi_dung
        WHERE (b.ma_nguoi_dung_a = ? OR b.ma_nguoi_dung_b = ?)
          AND b.trang_thai = 'Đang hoạt động'
          AND u.trang_thai_tai_khoan = 'Hoạt động'
          AND u.ma_nguoi_dung NOT IN (
              SELECT ma_nguoi_bi_chan FROM chan WHERE ma_nguoi_chan = ? AND ngay_bo_chan IS NULL
              UNION
              SELECT ma_nguoi_chan FROM chan WHERE ma_nguoi_bi_chan = ? AND ngay_bo_chan IS NULL
          )
        ORDER BY is_online DESC, u.ten_hien_thi ASC
    """, (uid, uid, uid, uid, uid, uid)).fetchall()

    friends_list = []
    for f in friends_rows:
        fd = dict(f)
        fd["han_che_online"] = fd["ma_nguoi_dung"] in restricted_ids
        friends_list.append(fd)

    friend_ids = {f["ma_nguoi_dung"] for f in friends_list}
    sent_ids = {r["ma_nguoi_nhan"] for r in sent_reqs}
    recv_ids = {r["ma_nguoi_gui"] for r in received_reqs}
    exclude_ids = friend_ids | sent_ids | recv_ids | {uid}

    query_sql = f"""
        SELECT u.ma_nguoi_dung, u.ten_hien_thi, u.username, u.ma_trinh_do, u.ma_quoc_gia, u.anh_dai_dien,
               {online_expr} AS is_online
        FROM nguoi_dung u
        LEFT JOIN cai_dat_rieng_tu c ON c.ma_nguoi_dung = u.ma_nguoi_dung
        WHERE u.trang_thai_tai_khoan = 'Hoạt động'
          AND u.ma_nguoi_dung NOT IN (
              SELECT ma_nguoi_bi_chan FROM chan WHERE ma_nguoi_chan = ? AND ngay_bo_chan IS NULL
              UNION
              SELECT ma_nguoi_chan FROM chan WHERE ma_nguoi_bi_chan = ? AND ngay_bo_chan IS NULL
          )
    """
    params = [uid, uid, uid]
    if q:
        clean_q = q.lstrip("@")
        query_sql += " AND (u.ten_hien_thi LIKE ? OR u.username LIKE ? OR CAST(u.ma_nguoi_dung AS TEXT) = ?)"
        params.extend([f"%{clean_q}%", f"%{clean_q}%", clean_q])

    candidates_raw = conn.execute(query_sql + " LIMIT 20", params).fetchall()
    suggestions = []
    for row in candidates_raw:
        if row["ma_nguoi_dung"] in exclude_ids:
            continue
        t_rows = conn.execute("""
            SELECT c.ten_tieng_anh FROM quan_tam q
            JOIN chu_de c ON c.ma_chu_de = q.ma_chu_de
            WHERE q.ma_nguoi_dung = ? LIMIT 3
        """, (row["ma_nguoi_dung"],)).fetchall()
        item = dict(row)
        item["han_che_online"] = item["ma_nguoi_dung"] in restricted_ids
        item["topics"] = [t["ten_tieng_anh"] for t in t_rows]
        suggestions.append(item)

    call_stats = conn.execute("""
        SELECT COUNT(*) AS cnt, COALESCE(SUM(p.thoi_luong_giay), 0) AS total_sec
        FROM phien_luyen_tap p
        JOIN tham_gia tg ON tg.ma_phien = p.ma_phien
        WHERE tg.ma_nguoi_dung = ? AND p.loai_phien = 'Gọi bạn bè'
    """, (uid,)).fetchone()

    total_sec = call_stats["total_sec"] if call_stats else 0
    total_talk_hours = round(total_sec / 3600, 1)

    conn.close()
    return render_template(
        "connect/friends.html",
        user=user,
        tab=tab,
        q=q,
        received_reqs=received_reqs,
        sent_reqs=sent_reqs,
        friends_list=friends_list,
        suggestions=suggestions,
        friend_calls_count=call_stats["cnt"] if call_stats else 0,
        total_talk_hours=total_talk_hours
    )


# ==================== NHẮN TIN VĂN BẢN 1-1 (KN-04) ====================
@connect_bp.route("/chat")
@connect_bp.route("/chat/<int:friend_id>")
@login_required
def chat(friend_id=None):
    uid = session["user_id"]
    conn = get_db()
    ensure_chat_schema(conn)

    user = conn.execute("SELECT * FROM nguoi_dung WHERE ma_nguoi_dung = ?", (uid,)).fetchone()
    user_lang = (user["ngon_ngu_giao_dien"] if user and user["ngon_ngu_giao_dien"] else "vi")
    now_utc = utc_now()
    now_str = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")

    online_expr = _online_expr_for_viewer(uid, "u.ma_nguoi_dung")
    friends_rows = conn.execute(f"""
        SELECT b.ma_quan_he,
               u.ma_nguoi_dung, u.ten_hien_thi, u.username, u.ma_trinh_do, u.anh_dai_dien, u.gioi_thieu,
               m.ten_muc_tieu,
               {online_expr} AS is_online,
               ct.ma_cuoc_tro_chuyen
        FROM ban_be b
        JOIN nguoi_dung u ON u.ma_nguoi_dung = CASE
            WHEN b.ma_nguoi_dung_a = ? THEN b.ma_nguoi_dung_b
            ELSE b.ma_nguoi_dung_a
        END
        LEFT JOIN muc_tieu m ON m.ma_muc_tieu = u.ma_muc_tieu
        LEFT JOIN cai_dat_rieng_tu c ON c.ma_nguoi_dung = u.ma_nguoi_dung
        LEFT JOIN cuoc_tro_chuyen ct ON ct.ma_quan_he = b.ma_quan_he
        WHERE (b.ma_nguoi_dung_a = ? OR b.ma_nguoi_dung_b = ?)
          AND b.trang_thai = 'Đang hoạt động'
          AND u.trang_thai_tai_khoan = 'Hoạt động'
          AND u.ma_nguoi_dung NOT IN (
              SELECT ma_nguoi_bi_chan FROM chan WHERE ma_nguoi_chan = ? AND ngay_bo_chan IS NULL
              UNION
              SELECT ma_nguoi_chan FROM chan WHERE ma_nguoi_bi_chan = ? AND ngay_bo_chan IS NULL
          )
        ORDER BY is_online DESC, u.ten_hien_thi ASC
    """, (uid, uid, uid, uid, uid, uid)).fetchall()

    conversations = []
    cur = conn.cursor()
    for f in friends_rows:
        item = dict(f)
        conv_id = item["ma_cuoc_tro_chuyen"]
        if not conv_id:
            cur.execute("INSERT INTO cuoc_tro_chuyen (ma_quan_he, ngay_tao) VALUES (?, ?) RETURNING ma_cuoc_tro_chuyen", (item["ma_quan_he"], now_str))
            ins_c = cur.fetchone()
            conv_id = ins_c[0] if ins_c else cur.lastrowid
            item["ma_cuoc_tro_chuyen"] = conv_id

        last_msg = conn.execute("""
            SELECT noi_dung,
                   COALESCE(trang_thai, 'Đã gửi') AS trang_thai,
                   COALESCE(ngay_gui, thoi_gian_gui, '') AS sent_at,
                   ma_nguoi_gui
            FROM tin_nhan
            WHERE ma_cuoc_tro_chuyen = ?
            ORDER BY ma_tin_nhan DESC LIMIT 1
        """, (conv_id,)).fetchone()
        if last_msg:
            item["last_msg"] = "Tin nhắn đã bị thu hồi" if last_msg["trang_thai"] == "Đã thu hồi" else last_msg["noi_dung"]
            tf = format_chat_time_fields(last_msg["sent_at"], now_utc=now_utc, lang=user_lang)
            item["last_time"] = tf["conv_time_label"]
            item["last_sent_at_iso"] = tf["sent_at_iso"]
        else:
            item["last_msg"] = "Bắt đầu cuộc trò chuyện luyện nói..."
            item["last_time"] = ""
            item["last_sent_at_iso"] = ""
        conversations.append(item)
    conn.commit()

    active_conv = None
    if conversations:
        if friend_id:
            active_conv = next((c for c in conversations if c["ma_nguoi_dung"] == friend_id), conversations[0])
        else:
            active_conv = conversations[0]

    messages = []
    partner_topics = []
    if active_conv:
        conv_id = active_conv["ma_cuoc_tro_chuyen"]
        msg_cnt = conn.execute("SELECT COUNT(*) FROM tin_nhan WHERE ma_cuoc_tro_chuyen = ?", (conv_id,)).fetchone()[0]
        if msg_cnt == 0:
            cur.execute("""
                INSERT INTO tin_nhan (ma_cuoc_tro_chuyen, ma_nguoi_gui, noi_dung, trang_thai, ngay_gui, thoi_gian_gui)
                VALUES (?, ?, ?, 'Đã gửi', ?, ?)
            """, (conv_id, active_conv["ma_nguoi_dung"], "Chào bạn! Hôm nay mình cùng luyện nói tiếng Anh chủ đề hằng ngày nhé?", now_str, now_str))
            conn.commit()

        conn.execute("""
            UPDATE tin_nhan SET trang_thai = 'Đã đọc'
            WHERE ma_cuoc_tro_chuyen = ? AND ma_nguoi_gui != ? AND COALESCE(trang_thai, 'Đã gửi') = 'Đã gửi'
        """, (conv_id, uid))
        conn.commit()

        raw_msgs = conn.execute("""
            SELECT t.*,
                   COALESCE(t.trang_thai, 'Đã gửi') AS trang_thai_hien_thi,
                   COALESCE(t.ngay_gui, t.thoi_gian_gui, '') AS sent_at,
                   u.ten_hien_thi AS sender_name, u.anh_dai_dien AS sender_avatar
            FROM tin_nhan t
            JOIN nguoi_dung u ON u.ma_nguoi_dung = t.ma_nguoi_gui
            WHERE t.ma_cuoc_tro_chuyen = ?
            ORDER BY t.ma_tin_nhan ASC
        """, (conv_id,)).fetchall()

        for m in raw_msgs:
            md = dict(m)
            md["trang_thai"] = md["trang_thai_hien_thi"]
            reacts = conn.execute("""
                SELECT bieu_tuong, COUNT(*) AS cnt
                FROM cam_xuc_tin_nhan
                WHERE ma_tin_nhan = ?
                GROUP BY bieu_tuong
            """, (md["ma_tin_nhan"],)).fetchall()
            md["reactions"] = [dict(r) for r in reacts]
            tf = format_chat_time_fields(md["sent_at"], now_utc=now_utc, lang=user_lang)
            md["sent_at_iso"] = tf["sent_at_iso"]
            md["time_hm"] = tf["time_hm"]
            md["date_key"] = tf["date_key"]
            md["date_label"] = tf["date_label"]
            md["full_label"] = tf["full_label"]
            messages.append(md)

        t_rows = conn.execute("""
            SELECT c.ten_tieng_anh FROM quan_tam q
            JOIN chu_de c ON c.ma_chu_de = q.ma_chu_de
            WHERE q.ma_nguoi_dung = ? LIMIT 3
        """, (active_conv["ma_nguoi_dung"],)).fetchall()
        partner_topics = [r["ten_tieng_anh"] for r in t_rows] or ["Education", "Technology", "Travel"]

    conn.close()
    return render_template(
        "connect/chat.html",
        user=user,
        conversations=conversations,
        active_conv=active_conv,
        messages=messages,
        partner_topics=partner_topics
    )


@connect_bp.route("/api/chat/send", methods=["POST"])
@login_required
def api_chat_send():
    uid = session["user_id"]
    data = request.get_json(silent=True) or {}
    conv_id = data.get("conv_id")
    content = (data.get("content") or "").strip()
    if not conv_id or not content:
        return jsonify({"ok": False, "error": "Nội dung trống"}), 400

    conn = get_db()
    ensure_chat_schema(conn)
    conv = conn.execute("""
        SELECT b.ma_nguoi_dung_a, b.ma_nguoi_dung_b, b.trang_thai
        FROM cuoc_tro_chuyen ct
        JOIN ban_be b ON b.ma_quan_he = ct.ma_quan_he
        WHERE ct.ma_cuoc_tro_chuyen = ?
    """, (conv_id,)).fetchone()
    if not conv or conv["trang_thai"] != "Đang hoạt động" or uid not in (conv["ma_nguoi_dung_a"], conv["ma_nguoi_dung_b"]):
        conn.close()
        return jsonify({"ok": False, "error": "Không có quyền gửi tin nhắn"}), 403

    receiver_id = conv["ma_nguoi_dung_b"] if conv["ma_nguoi_dung_a"] == uid else conv["ma_nguoi_dung_a"]
    blocked = conn.execute("""
        SELECT 1 FROM chan
        WHERE ((ma_nguoi_chan = ? AND ma_nguoi_bi_chan = ?) OR (ma_nguoi_chan = ? AND ma_nguoi_bi_chan = ?))
          AND ngay_bo_chan IS NULL
        LIMIT 1
    """, (uid, receiver_id, receiver_id, uid)).fetchone()
    if blocked:
        conn.close()
        return jsonify({"ok": False, "error": "Không thể gửi tin nhắn do đã chặn hoặc bị chặn."}), 403

    now_utc = utc_now()
    now_str = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO tin_nhan (ma_cuoc_tro_chuyen, ma_nguoi_gui, noi_dung, trang_thai, ngay_gui, thoi_gian_gui)
        VALUES (?, ?, ?, 'Đã gửi', ?, ?)
        RETURNING ma_tin_nhan
    """, (conv_id, uid, content, now_str, now_str))
    ins_m = cur.fetchone()
    msg_id = ins_m[0] if ins_m else cur.lastrowid

    sender = conn.execute("SELECT ten_hien_thi, username, ngon_ngu_giao_dien FROM nguoi_dung WHERE ma_nguoi_dung = ?", (uid,)).fetchone()
    sender_name = (sender["ten_hien_thi"] or sender["username"] or "Bạn học") if sender else "Bạn học"
    user_lang = (sender["ngon_ngu_giao_dien"] if sender and sender["ngon_ngu_giao_dien"] else "vi")
    create_notification(
        conn,
        receiver_id,
        f"Tin nhắn mới từ {sender_name}",
        content[:120],
        loai_thong_bao="info",
        lien_ket=url_for("connect.chat", friend_id=uid),
        ma_doi_tuong=uid,
    )

    conn.commit()
    conn.close()
    tf = format_chat_time_fields(now_str, now_utc=now_utc, lang=user_lang)
    return jsonify({
        "ok": True,
        "msg_id": msg_id,
        "content": content,
        "sent_at_iso": tf["sent_at_iso"],
        "time_hm": tf["time_hm"],
        "date_key": tf["date_key"],
        "date_label": tf["date_label"],
        "full_label": tf["full_label"],
        "conv_time_label": tf["conv_time_label"],
    })


@connect_bp.route("/api/chat/poll/<int:conv_id>", methods=["GET"])
@login_required
def api_chat_poll(conv_id):
    uid = session["user_id"]
    conn = get_db()
    ensure_chat_schema(conn)
    conv = conn.execute("""
        SELECT b.ma_nguoi_dung_a, b.ma_nguoi_dung_b, b.trang_thai
        FROM cuoc_tro_chuyen ct
        JOIN ban_be b ON b.ma_quan_he = ct.ma_quan_he
        WHERE ct.ma_cuoc_tro_chuyen = ?
    """, (conv_id,)).fetchone()
    if not conv or conv["trang_thai"] != "Đang hoạt động" or uid not in (conv["ma_nguoi_dung_a"], conv["ma_nguoi_dung_b"]):
        conn.close()
        return jsonify({"ok": False, "error": "Không có quyền truy cập"}), 403

    conn.execute("""
        UPDATE tin_nhan SET trang_thai = 'Đã đọc'
        WHERE ma_cuoc_tro_chuyen = ? AND ma_nguoi_gui != ? AND COALESCE(trang_thai, 'Đã gửi') = 'Đã gửi'
    """, (conv_id, uid))
    conn.commit()

    raw_msgs = conn.execute("""
        SELECT t.ma_tin_nhan, t.ma_nguoi_gui, t.noi_dung,
               COALESCE(t.trang_thai, 'Đã gửi') AS trang_thai,
               COALESCE(t.ngay_gui, t.thoi_gian_gui, '') AS sent_at
        FROM tin_nhan t
        WHERE t.ma_cuoc_tro_chuyen = ?
        ORDER BY t.ma_tin_nhan ASC
    """, (conv_id,)).fetchall()

    user_row = conn.execute("SELECT ngon_ngu_giao_dien FROM nguoi_dung WHERE ma_nguoi_dung = ?", (uid,)).fetchone()
    user_lang = (user_row["ngon_ngu_giao_dien"] if user_row and user_row["ngon_ngu_giao_dien"] else "vi")
    now_utc = utc_now()

    messages = []
    for m in raw_msgs:
        md = dict(m)
        reacts = conn.execute("""
            SELECT bieu_tuong, COUNT(*) AS cnt
            FROM cam_xuc_tin_nhan
            WHERE ma_tin_nhan = ?
            GROUP BY bieu_tuong
        """, (md["ma_tin_nhan"],)).fetchall()
        md["reactions"] = [dict(r) for r in reacts]
        tf = format_chat_time_fields(md["sent_at"], now_utc=now_utc, lang=user_lang)
        md["sent_at_iso"] = tf["sent_at_iso"]
        md["time_hm"] = tf["time_hm"]
        md["date_key"] = tf["date_key"]
        md["date_label"] = tf["date_label"]
        md["full_label"] = tf["full_label"]
        md["conv_time_label"] = tf["conv_time_label"]
        messages.append(md)

    conn.close()
    return jsonify({"ok": True, "messages": messages})


@connect_bp.route("/api/chat/recall", methods=["POST"])
@login_required
def api_chat_recall():
    uid = session["user_id"]
    data = request.get_json(silent=True) or {}
    msg_id = data.get("msg_id")
    conn = get_db()
    ensure_chat_schema(conn)
    msg = conn.execute("""
        SELECT *, COALESCE(ngay_gui, thoi_gian_gui) AS sent_at
        FROM tin_nhan WHERE ma_tin_nhan = ? AND ma_nguoi_gui = ?
    """, (msg_id, uid)).fetchone()
    if not msg:
        conn.close()
        return jsonify({"ok": False}), 403

    sent_dt = parse_utc_dt(msg["sent_at"])
    if sent_dt and (utc_now() - sent_dt).total_seconds() > 300:
        conn.close()
        return jsonify({"ok": False, "error": "Chỉ được thu hồi tin nhắn trong vòng 5 phút sau khi gửi."}), 400

    conn.execute("UPDATE tin_nhan SET trang_thai = 'Đã thu hồi' WHERE ma_tin_nhan = ?", (msg_id,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


@connect_bp.route("/api/chat/react", methods=["POST"])
@login_required
def api_chat_react():
    uid = session["user_id"]
    data = request.get_json(silent=True) or {}
    msg_id = data.get("msg_id")
    emoji = data.get("emoji", "👍")
    conn = get_db()
    ensure_chat_schema(conn)
    existing = conn.execute("SELECT bieu_tuong FROM cam_xuc_tin_nhan WHERE ma_tin_nhan = ? AND ma_nguoi_dung = ?", (msg_id, uid)).fetchone()
    if existing and existing["bieu_tuong"] == emoji:
        conn.execute("DELETE FROM cam_xuc_tin_nhan WHERE ma_tin_nhan = ? AND ma_nguoi_dung = ?", (msg_id, uid))
    else:
        conn.execute("""
            INSERT INTO cam_xuc_tin_nhan (ma_tin_nhan, ma_nguoi_dung, bieu_tuong)
            VALUES (?, ?, ?)
            ON CONFLICT(ma_tin_nhan, ma_nguoi_dung) DO UPDATE SET bieu_tuong = excluded.bieu_tuong
        """, (msg_id, uid, emoji))
    conn.commit()
    reacts = conn.execute("""
        SELECT bieu_tuong, COUNT(*) AS cnt FROM cam_xuc_tin_nhan WHERE ma_tin_nhan = ? GROUP BY bieu_tuong
    """, (msg_id,)).fetchall()
    conn.close()
    return jsonify({"ok": True, "reactions": [dict(r) for r in reacts]})
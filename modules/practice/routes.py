from datetime import datetime, timedelta
from functools import wraps
from flask import Blueprint, render_template, request, redirect, url_for, session, jsonify
from core.database import get_db

practice_bp = Blueprint("practice", __name__, url_prefix="/practice")


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("account.login"))
        return f(*args, **kwargs)
    return decorated


def ensure_practice_schema(conn):
    try:
        rows = conn.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_name = 'phien_luyen_tap'
            """
        ).fetchall()
        cols = [r[0] for r in rows]
    except Exception:
        try:
            rows = conn.execute("PRAGMA table_info(phien_luyen_tap)").fetchall()
            cols = [r["name"] if isinstance(r, dict) else r[1] for r in rows]
        except Exception:
            cols = []

    if "thoi_diem_ket_thuc" not in cols:
        conn.execute("ALTER TABLE phien_luyen_tap ADD COLUMN thoi_diem_ket_thuc TEXT")
    if "thoi_luong_giay" not in cols:
        conn.execute("ALTER TABLE phien_luyen_tap ADD COLUMN thoi_luong_giay INTEGER DEFAULT 0")

    conn.execute("""
        CREATE TABLE IF NOT EXISTS danh_gia_phien (
            ma_danh_gia SERIAL PRIMARY KEY,
            ma_phien INTEGER NOT NULL,
            ma_nguoi_danh_gia INTEGER NOT NULL,
            ma_nguoi_duoc_danh_gia INTEGER NOT NULL,
            diem_sao INTEGER DEFAULT 5,
            nhan_xet TEXT,
            ngay_tao TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS webrtc_peers (
            ma_phien INTEGER NOT NULL,
            ma_nguoi_dung INTEGER NOT NULL,
            peer_id TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (ma_phien, ma_nguoi_dung)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS matching_queue (
            ma_nguoi_dung INTEGER PRIMARY KEY,
            ma_chu_de TEXT DEFAULT 'TOP-01',
            trang_thai TEXT NOT NULL DEFAULT 'waiting',
            ma_phien INTEGER,
            updated_at TEXT NOT NULL
        )
    """)
    conn.commit()


def insert_tham_gia(conn, session_id, user_id, role, now_str):
    try:
        cols_info = conn.execute(
            """
            SELECT column_name, data_type, is_nullable
            FROM information_schema.columns
            WHERE table_name = 'tham_gia'
            ORDER BY ordinal_position
            """
        ).fetchall()
    except Exception:
        cols_info = []

    if not cols_info:
        conn.execute(
            """
            INSERT INTO tham_gia (ma_phien, ma_nguoi_dung, vai_tro)
            VALUES (?, ?, ?)
            ON CONFLICT DO NOTHING
            """,
            (session_id, user_id, role),
        )
        return

    col_names = [c[0] for c in cols_info]
    col_values = {}
    for idx, c in enumerate(cols_info):
        cname = c[0]
        ctype = (c[1] or "").upper()
        not_null = (str(c[2]).upper() == "NO")
        if idx == 0 or cname == "ma_phien":
            col_values[cname] = session_id
        elif idx == 1 or cname == "ma_nguoi_dung":
            col_values[cname] = user_id
        elif idx == 2 or "vai_tro" in cname or "trang_thai" in cname or "loai" in cname:
            col_values[cname] = role
        elif "thoi_diem" in cname or "ngay" in cname or "time" in cname:
            col_values[cname] = now_str if not_null else None
        elif not_null:
            col_values[cname] = 0 if "INT" in ctype else now_str
        else:
            col_values[cname] = None

    placeholders = ", ".join(["?"] * len(col_names))
    cols_sql = ", ".join(col_names)
    conn.execute(
        f"INSERT INTO tham_gia ({cols_sql}) VALUES ({placeholders}) ON CONFLICT DO NOTHING",
        [col_values[name] for name in col_names],
    )


def _find_waiting_partner(conn, uid, exclude_partner_id=0):
    """Chỉ tìm người ĐANG CHỦ ĐỘNG bấm ghép đôi (waiting) và còn heartbeat trong 15 giây gần nhất."""
    cutoff_str = (datetime.now() - timedelta(seconds=15)).strftime("%Y-%m-%d %H:%M:%S")
    return conn.execute("""
        SELECT mq.ma_nguoi_dung, mq.ma_chu_de, u.ten_hien_thi, u.ma_trinh_do
        FROM matching_queue mq
        JOIN nguoi_dung u ON u.ma_nguoi_dung = mq.ma_nguoi_dung
        WHERE mq.trang_thai = 'waiting'
          AND mq.ma_nguoi_dung NOT IN (?, ?)
          AND mq.updated_at >= ?
          AND u.trang_thai_tai_khoan = 'Hoạt động'
          AND mq.ma_nguoi_dung NOT IN (
              SELECT ma_nguoi_bi_chan FROM chan WHERE ma_nguoi_chan = ? AND ngay_bo_chan IS NULL
              UNION
              SELECT ma_nguoi_chan FROM chan WHERE ma_nguoi_bi_chan = ? AND ngay_bo_chan IS NULL
          )
        ORDER BY mq.updated_at ASC
        LIMIT 1
    """, (uid, exclude_partner_id, cutoff_str, uid, uid)).fetchone()


@practice_bp.route("/api/match/join", methods=["POST"])
@login_required
def api_match_join():
    uid = session["user_id"]
    data = request.get_json(silent=True) or {}
    topic_id = (data.get("topic_id") or "TOP-01").strip()

    conn = get_db()
    ensure_practice_schema(conn)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Đưa bản thân vào hàng đợi chờ ghép
    conn.execute("""
        INSERT INTO matching_queue (ma_nguoi_dung, ma_chu_de, trang_thai, ma_phien, updated_at)
        VALUES (?, ?, 'waiting', NULL, ?)
        ON CONFLICT(ma_nguoi_dung)
        DO UPDATE SET ma_chu_de = EXCLUDED.ma_chu_de,
                      trang_thai = 'waiting',
                      ma_phien = NULL,
                      updated_at = EXCLUDED.updated_at
    """, (uid, topic_id, now_str))

    candidate = _find_waiting_partner(conn, uid)
    if candidate:
        partner_id = candidate["ma_nguoi_dung"]
        row_new = conn.execute("""
            INSERT INTO phien_luyen_tap (loai_phien, ma_chu_de, thoi_diem_bat_dau, thoi_diem_ket_noi, trang_thai)
            VALUES ('Ghép cặp', ?, ?, ?, 'Đang gọi')
            RETURNING ma_phien
        """, (topic_id, now_str, now_str)).fetchone()
        new_sid = row_new[0]

        insert_tham_gia(conn, new_sid, uid, "Được ghép", now_str)
        insert_tham_gia(conn, new_sid, partner_id, "Được ghép", now_str)

        conn.execute("""
            UPDATE matching_queue
            SET trang_thai = 'matched', ma_phien = ?, updated_at = ?
            WHERE ma_nguoi_dung IN (?, ?)
        """, (new_sid, now_str, uid, partner_id))
        conn.commit()
        conn.close()
        return jsonify({
            "ok": True,
            "matched": True,
            "session_id": new_sid,
            "partner_name": candidate["ten_hien_thi"] or "Bạn học LEATAL",
            "partner_level": candidate["ma_trinh_do"] or "B1",
        })

    conn.commit()
    conn.close()
    return jsonify({"ok": True, "matched": False})


@practice_bp.route("/api/match/status", methods=["GET"])
@login_required
def api_match_status():
    uid = session["user_id"]
    conn = get_db()
    ensure_practice_schema(conn)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    row = conn.execute(
        "SELECT trang_thai, ma_phien FROM matching_queue WHERE ma_nguoi_dung = ?",
        (uid,),
    ).fetchone()

    if not row:
        conn.close()
        return jsonify({"ok": True, "in_queue": False, "matched": False})

    if row["trang_thai"] == "matched" and row["ma_phien"]:
        sid = row["ma_phien"]
        conn.execute("DELETE FROM matching_queue WHERE ma_nguoi_dung = ?", (uid,))
        conn.commit()
        conn.close()
        return jsonify({"ok": True, "in_queue": False, "matched": True, "session_id": sid})

    # Cập nhật heartbeat để giữ trạng thái đang chờ
    conn.execute(
        "UPDATE matching_queue SET updated_at = ? WHERE ma_nguoi_dung = ? AND trang_thai = 'waiting'",
        (now_str, uid),
    )
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "in_queue": True, "matched": False})


@practice_bp.route("/api/match/leave", methods=["POST"])
@login_required
def api_match_leave():
    uid = session["user_id"]
    conn = get_db()
    ensure_practice_schema(conn)
    conn.execute("DELETE FROM matching_queue WHERE ma_nguoi_dung = ?", (uid,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


@practice_bp.route("/room")
@practice_bp.route("/room/<int:session_id>")
@login_required
def room(session_id=None):
    uid = session["user_id"]
    conn = get_db()
    ensure_practice_schema(conn)

    user = conn.execute("SELECT * FROM nguoi_dung WHERE ma_nguoi_dung = ?", (uid,)).fetchone()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    req_partner_id = request.args.get("partner_id", type=int)

    # Xóa khỏi hàng đợi nếu đã vào phòng
    conn.execute("DELETE FROM matching_queue WHERE ma_nguoi_dung = ?", (uid,))
    conn.commit()

    phien = None
    partner = None

    if session_id:
        phien = conn.execute("SELECT * FROM phien_luyen_tap WHERE ma_phien = ?", (session_id,)).fetchone()
        if phien:
            partner = conn.execute("""
                SELECT u.* FROM tham_gia tg
                JOIN nguoi_dung u ON u.ma_nguoi_dung = tg.ma_nguoi_dung
                WHERE tg.ma_phien = ? AND tg.ma_nguoi_dung != ?
                LIMIT 1
            """, (phien["ma_phien"], uid)).fetchone()

    if not phien or not partner:
        if req_partner_id:
            existing_shared = conn.execute("""
                SELECT p.* FROM phien_luyen_tap p
                JOIN tham_gia tg1 ON tg1.ma_phien = p.ma_phien AND tg1.ma_nguoi_dung = ?
                JOIN tham_gia tg2 ON tg2.ma_phien = p.ma_phien AND tg2.ma_nguoi_dung = ?
                WHERE p.trang_thai = 'Đang gọi'
                ORDER BY p.ma_phien DESC LIMIT 1
            """, (uid, req_partner_id)).fetchone()
            if existing_shared:
                phien = existing_shared
            partner = conn.execute("SELECT * FROM nguoi_dung WHERE ma_nguoi_dung = ?", (req_partner_id,)).fetchone()

            if not phien and partner:
                row_new = conn.execute("""
                    INSERT INTO phien_luyen_tap (loai_phien, ma_chu_de, thoi_diem_bat_dau, thoi_diem_ket_noi, trang_thai)
                    VALUES ('Gọi bạn bè', 'TOP-01', ?, ?, 'Đang gọi')
                    RETURNING ma_phien
                """, (now_str, now_str)).fetchone()
                new_sid = row_new[0]
                insert_tham_gia(conn, new_sid, uid, "Được ghép", now_str)
                insert_tham_gia(conn, new_sid, partner["ma_nguoi_dung"], "Được ghép", now_str)
                conn.commit()
                phien = conn.execute("SELECT * FROM phien_luyen_tap WHERE ma_phien = ?", (new_sid,)).fetchone()
        else:
            # Không có session_id và không phải mời gọi trực tiếp -> chỉ ghép với người đang waiting
            candidate = _find_waiting_partner(conn, uid)
            if not candidate:
                conn.close()
                return redirect(url_for("connect.lobby"))

            partner_id = candidate["ma_nguoi_dung"]
            topic_id = candidate["ma_chu_de"] or "TOP-01"
            row_new = conn.execute("""
                INSERT INTO phien_luyen_tap (loai_phien, ma_chu_de, thoi_diem_bat_dau, thoi_diem_ket_noi, trang_thai)
                VALUES ('Ghép cặp', ?, ?, ?, 'Đang gọi')
                RETURNING ma_phien
            """, (topic_id, now_str, now_str)).fetchone()
            new_sid = row_new[0]
            insert_tham_gia(conn, new_sid, uid, "Được ghép", now_str)
            insert_tham_gia(conn, new_sid, partner_id, "Được ghép", now_str)
            conn.execute("""
                UPDATE matching_queue
                SET trang_thai = 'matched', ma_phien = ?, updated_at = ?
                WHERE ma_nguoi_dung = ?
            """, (new_sid, now_str, partner_id))
            conn.commit()
            phien = conn.execute("SELECT * FROM phien_luyen_tap WHERE ma_phien = ?", (new_sid,)).fetchone()
            partner = conn.execute("SELECT * FROM nguoi_dung WHERE ma_nguoi_dung = ?", (partner_id,)).fetchone()

    topic_row = conn.execute("SELECT * FROM chu_de WHERE ma_chu_de = ?", (phien["ma_chu_de"] or "TOP-01",)).fetchone()
    topic_name = topic_row["ten_tieng_anh"] if topic_row else "Daily Life & Routines"

    partner_info = {
        "id": partner["ma_nguoi_dung"] if partner else 0,
        "name": (partner["ten_hien_thi"] if partner and partner["ten_hien_thi"] else "Sarah"),
        "level": (partner["ma_trinh_do"] if partner and partner["ma_trinh_do"] else "B1"),
        "avatar": partner["anh_dai_dien"] if partner else None,
        "bio": (partner["gioi_thieu"] if partner and partner["gioi_thieu"] else "I love practicing natural English conversation!")
    }

    conn.close()
    return render_template(
        "practice/room.html",
        user=user,
        current_user=user,
        phien=phien,
        partner=partner_info,
        topic_name=topic_name
    )


@practice_bp.route("/api/peer/register", methods=["POST"])
@login_required
def api_peer_register():
    uid = session["user_id"]
    data = request.get_json(silent=True) or {}
    session_id = int(data.get("session_id") or 0)
    peer_id = (data.get("peer_id") or "").strip()

    if not session_id or not peer_id:
        return jsonify({"ok": False, "error": "Thiếu session_id hoặc peer_id"}), 400

    conn = get_db()
    ensure_practice_schema(conn)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute("""
        INSERT INTO webrtc_peers (ma_phien, ma_nguoi_dung, peer_id, updated_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(ma_phien, ma_nguoi_dung)
        DO UPDATE SET peer_id = EXCLUDED.peer_id, updated_at = EXCLUDED.updated_at
    """, (session_id, uid, peer_id, now_str))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


@practice_bp.route("/api/peer/partner/<int:session_id>", methods=["GET"])
@login_required
def api_peer_partner(session_id):
    uid = session["user_id"]
    conn = get_db()
    ensure_practice_schema(conn)
    row = conn.execute("""
        SELECT wp.peer_id, u.ten_hien_thi, u.ma_trinh_do
        FROM webrtc_peers wp
        JOIN nguoi_dung u ON u.ma_nguoi_dung = wp.ma_nguoi_dung
        WHERE wp.ma_phien = ? AND wp.ma_nguoi_dung != ?
        ORDER BY wp.updated_at DESC LIMIT 1
    """, (session_id, uid)).fetchone()
    conn.close()

    if not row:
        return jsonify({"ok": True, "ready": False})

    return jsonify({
        "ok": True,
        "ready": True,
        "partner_peer_id": row["peer_id"],
        "partner_name": row["ten_hien_thi"],
        "partner_level": row["ma_trinh_do"] or "B1"
    })


@practice_bp.route("/api/end", methods=["POST"])
@login_required
def api_end_call():
    uid = session["user_id"]
    data = request.get_json(silent=True) or {}
    session_id = data.get("session_id")
    duration_sec = int(data.get("duration_sec") or 0)
    rating = int(data.get("rating") or 5)
    partner_id = int(data.get("partner_id") or 0)
    note = (data.get("note") or "").strip()

    conn = get_db()
    ensure_practice_schema(conn)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    if session_id:
        conn.execute("""
            UPDATE phien_luyen_tap
            SET trang_thai = 'Hoàn thành',
                thoi_diem_ket_thuc = ?,
                thoi_luong_giay = ?
            WHERE ma_phien = ?
        """, (now_str, duration_sec, session_id))

        if partner_id and partner_id != uid:
            conn.execute("""
                INSERT INTO danh_gia_phien (ma_phien, ma_nguoi_danh_gia, ma_nguoi_duoc_danh_gia, diem_sao, nhan_xet, ngay_tao)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (session_id, uid, partner_id, rating, note, now_str))

    conn.commit()
    conn.close()
    return jsonify({"ok": True})


@practice_bp.route("/api/next", methods=["POST"])
@login_required
def api_next_partner():
    uid = session["user_id"]
    data = request.get_json(silent=True) or {}
    session_id = data.get("session_id")
    current_partner_id = int(data.get("partner_id") or 0)
    duration_sec = int(data.get("duration_sec") or 0)

    conn = get_db()
    ensure_practice_schema(conn)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    topic_id = "TOP-01"
    if session_id:
        old_p = conn.execute("SELECT ma_chu_de FROM phien_luyen_tap WHERE ma_phien = ?", (session_id,)).fetchone()
        if old_p and old_p["ma_chu_de"]:
            topic_id = old_p["ma_chu_de"]
        conn.execute("""
            UPDATE phien_luyen_tap
            SET trang_thai = 'Đã kết thúc',
                thoi_diem_ket_thuc = ?,
                thoi_luong_giay = ?,
                ly_do_ket_thuc = 'Next'
            WHERE ma_phien = ?
        """, (now_str, duration_sec, session_id))

    # Chỉ ghép với người cũng đang bấm chờ ghép đôi (waiting)
    candidate = _find_waiting_partner(conn, uid, exclude_partner_id=current_partner_id)

    if not candidate:
        conn.commit()
        conn.close()
        return jsonify({"ok": False, "error": "Hiện chưa có người học nào khác đang chờ ghép cặp."})

    row_new = conn.execute("""
        INSERT INTO phien_luyen_tap (loai_phien, ma_chu_de, thoi_diem_bat_dau, thoi_diem_ket_noi, trang_thai)
        VALUES ('Ghép cặp', ?, ?, ?, 'Đang gọi')
        RETURNING ma_phien
    """, (topic_id, now_str, now_str)).fetchone()
    new_sid = row_new[0]

    insert_tham_gia(conn, new_sid, uid, "Được ghép", now_str)
    insert_tham_gia(conn, new_sid, candidate["ma_nguoi_dung"], "Được ghép", now_str)

    conn.execute("""
        UPDATE matching_queue
        SET trang_thai = 'matched', ma_phien = ?, updated_at = ?
        WHERE ma_nguoi_dung = ?
    """, (new_sid, now_str, candidate["ma_nguoi_dung"]))

    conn.commit()
    conn.close()
    return jsonify({
        "ok": True,
        "new_session_id": new_sid,
        "partner_name": candidate["ten_hien_thi"] or "Bạn học LEATAL",
        "partner_level": candidate["ma_trinh_do"] or "B1"
    })


@practice_bp.route("/api/incoming-call", methods=["GET"])
@login_required
def api_incoming_call():
    uid = session["user_id"]
    conn = get_db()
    ensure_practice_schema(conn)

    row = conn.execute("""
        SELECT p.ma_phien, p.thoi_diem_bat_dau,
               u.ma_nguoi_dung AS caller_id,
               u.ten_hien_thi AS caller_name,
               u.ma_trinh_do AS caller_level,
               u.anh_dai_dien AS caller_avatar
        FROM phien_luyen_tap p
        JOIN tham_gia tg_me ON tg_me.ma_phien = p.ma_phien AND tg_me.ma_nguoi_dung = ?
        JOIN tham_gia tg_caller ON tg_caller.ma_phien = p.ma_phien AND tg_caller.ma_nguoi_dung != ?
        JOIN nguoi_dung u ON u.ma_nguoi_dung = tg_caller.ma_nguoi_dung
        WHERE p.trang_thai = 'Đang gọi'
          AND p.loai_phien = 'Gọi bạn bè'
          AND p.ma_phien NOT IN (
              SELECT ma_phien FROM webrtc_peers WHERE ma_nguoi_dung = ?
          )
        ORDER BY p.ma_phien DESC
        LIMIT 1
    """, (uid, uid, uid)).fetchone()
    conn.close()

    if not row:
        return jsonify({"ok": True, "has_call": False})

    return jsonify({
        "ok": True,
        "has_call": True,
        "session_id": row["ma_phien"],
        "caller_id": row["caller_id"],
        "caller_name": row["caller_name"] or "Bạn học LEATAL",
        "caller_level": row["caller_level"] or "B1",
        "caller_avatar": row["caller_avatar"]
    })


@practice_bp.route("/api/decline-call", methods=["POST"])
@login_required
def api_decline_call():
    data = request.get_json(silent=True) or {}
    session_id = int(data.get("session_id") or 0)
    if session_id:
        conn = get_db()
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn.execute("""
            UPDATE phien_luyen_tap
            SET trang_thai = 'Đã từ chối',
                thoi_diem_ket_thuc = ?
            WHERE ma_phien = ?
        """, (now_str, session_id))
        conn.commit()
        conn.close()
    return jsonify({"ok": True})
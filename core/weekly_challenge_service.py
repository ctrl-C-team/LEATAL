"""Dịch vụ quản lý Thử thách tuần cá nhân hóa cho từng tài khoản người dùng LEATAL.

Tách riêng khỏi home_content_service để dễ bảo trì, debug và đảm bảo mỗi tài khoản
tự sinh/chạy thử thách theo hồ sơ, trình độ và dữ liệu hoạt động thực tế của chính mình.
"""

from datetime import datetime, timedelta

from core.home_content_service import (
    CONTENT_SELECT_SQL,
    _call_gemini_json,
    _is_active_today,
    _is_pg,
    _now_str,
    _row_to_dict,
    _today_str,
    check_sensitive_flags,
    get_content_item,
)

CHALLENGE_TARGET_TYPES = {
    "practice_minutes": {
        "label_vi": "Số phút luyện nói trong tuần",
        "label_en": "Weekly speaking minutes",
        "unit_vi": "phút",
        "unit_en": "min",
        "default_target": 15,
    },
    "completed_sessions": {
        "label_vi": "Số phiên gọi 1-1 hoàn thành",
        "label_en": "Completed 1-on-1 calls",
        "unit_vi": "phiên",
        "unit_en": "calls",
        "default_target": 3,
    },
    "unique_topics": {
        "label_vi": "Số chủ đề khác nhau đã nói",
        "label_en": "Different topics practiced",
        "unit_vi": "chủ đề",
        "unit_en": "topics",
        "default_target": 2,
    },
    "new_friends": {
        "label_vi": "Số bạn học mới kết nối",
        "label_en": "New friends connected",
        "unit_vi": "bạn",
        "unit_en": "friends",
        "default_target": 2,
    },
    "session_ratings": {
        "label_vi": "Số lượt đánh giá sau cuộc gọi",
        "label_en": "Post-call ratings submitted",
        "unit_vi": "lượt",
        "unit_en": "ratings",
        "default_target": 2,
    },
}


def _safe_rollback(conn):
    try:
        conn.rollback()
    except Exception:
        pass


def _parse_dt_prefix(raw):
    text = str(raw or "").strip()[:19].replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _table_columns(conn, table_name):
    if _is_pg(conn):
        rows = conn.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = ?",
            (table_name,),
        ).fetchall()
        return {r[0] for r in rows}
    rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {r[1] for r in rows}


def _week_bounds(today=None):
    """Trả về (tuan_iso, monday_dt, days_left_in_week) theo tuần ISO hiện tại."""
    if today:
        try:
            ref_date = datetime.strptime(today[:10], "%Y-%m-%d").date()
        except ValueError:
            ref_date = datetime.now().date()
    else:
        ref_date = datetime.now().date()

    iso_year, iso_week, _ = ref_date.isocalendar()
    monday_date = ref_date - timedelta(days=ref_date.weekday())
    monday_dt = datetime.combine(monday_date, datetime.min.time())
    days_left = max(1, 7 - ref_date.weekday())
    return f"{iso_year}-W{iso_week:02d}", monday_dt, days_left


def ensure_weekly_challenge_schema(conn):
    """Khởi tạo và nâng cấp an toàn bảng tham_gia_thu_thach trên cả PostgreSQL và SQLite."""
    pk_def = "SERIAL PRIMARY KEY" if _is_pg(conn) else "INTEGER PRIMARY KEY AUTOINCREMENT"
    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS tham_gia_thu_thach (
            ma_tham_gia {pk_def},
            ma_nguoi_dung INTEGER NOT NULL,
            ma_noi_dung INTEGER NOT NULL DEFAULT 0,
            tuan_iso VARCHAR(16) NOT NULL,
            tieu_de_en TEXT NOT NULL DEFAULT '',
            tieu_de_vi TEXT NOT NULL DEFAULT '',
            noi_dung_en TEXT NOT NULL DEFAULT '',
            noi_dung_vi TEXT NOT NULL DEFAULT '',
            target_type VARCHAR(40) NOT NULL DEFAULT 'practice_minutes',
            target_value INTEGER NOT NULL DEFAULT 15,
            nguon VARCHAR(30) NOT NULL DEFAULT 'ca_nhan_he_thong',
            trang_thai VARCHAR(30) NOT NULL DEFAULT 'dang_chon',
            ngay_tham_gia TEXT NOT NULL DEFAULT '',
            ngay_hoan_thanh TEXT NOT NULL DEFAULT ''
        )
    """)

    cols = _table_columns(conn, "tham_gia_thu_thach")
    extra_cols = (
        ("tieu_de_en", "TEXT NOT NULL DEFAULT ''"),
        ("tieu_de_vi", "TEXT NOT NULL DEFAULT ''"),
        ("noi_dung_en", "TEXT NOT NULL DEFAULT ''"),
        ("noi_dung_vi", "TEXT NOT NULL DEFAULT ''"),
        ("target_type", "VARCHAR(40) NOT NULL DEFAULT 'practice_minutes'"),
        ("target_value", "INTEGER NOT NULL DEFAULT 15"),
        ("nguon", "VARCHAR(30) NOT NULL DEFAULT 'ca_nhan_he_thong'"),
    )
    for col_name, col_def in extra_cols:
        if col_name not in cols:
            conn.execute(f"ALTER TABLE tham_gia_thu_thach ADD COLUMN {col_name} {col_def}")

    if _is_pg(conn):
        for sql in (
            "ALTER TABLE tham_gia_thu_thach DROP CONSTRAINT IF EXISTS tham_gia_thu_thach_ma_nguoi_dung_tuan_iso_key",
            "ALTER TABLE tham_gia_thu_thach DROP CONSTRAINT IF EXISTS tham_gia_thu_thach_ma_nguoi_dung_ma_noi_dung_tuan_iso_key",
            "DROP INDEX IF EXISTS idx_tgtt_user_item_week",
        ):
            try:
                conn.execute(sql)
            except Exception:
                _safe_rollback(conn)

    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_tgtt_user_week ON tham_gia_thu_thach (ma_nguoi_dung, tuan_iso)"
    )
    conn.commit()


def _build_user_profile_context(conn, user_id):
    """Đọc hồ sơ thật (trình độ, mục tiêu, chủ đề quan tâm, lịch sử gọi) của chính tài khoản."""
    ctx = {
        "level": "B1",
        "goal_vi": "giao tiếp tự nhiên",
        "goal_en": "natural conversation",
        "topics": [],
        "total_calls": 0,
        "total_friends": 0,
    }
    if not user_id:
        return ctx

    try:
        u = conn.execute(
            "SELECT ma_trinh_do, ma_muc_tieu FROM nguoi_dung WHERE ma_nguoi_dung = ?",
            (user_id,),
        ).fetchone()
        if u:
            if u[0]:
                ctx["level"] = str(u[0]).strip()
            if u[1]:
                gl = conn.execute(
                    "SELECT ten_muc_tieu FROM muc_tieu WHERE ma_muc_tieu = ?",
                    (u[1],),
                ).fetchone()
                if gl and gl[0]:
                    ctx["goal_vi"] = str(gl[0]).strip()
    except Exception:
        _safe_rollback(conn)

    try:
        q_topics = conn.execute(
            """
            SELECT c.ten_tieng_anh, c.ten_tieng_viet
            FROM quan_tam qt
            JOIN chu_de c ON c.ma_chu_de = qt.ma_chu_de
            WHERE qt.ma_nguoi_dung = ?
            ORDER BY qt.muc_do_uu_tien ASC
            LIMIT 5
            """,
            (user_id,),
        ).fetchall()
        ctx["topics"] = [(str(r[0]), str(r[1])) for r in q_topics if r[0] or r[1]]
    except Exception:
        _safe_rollback(conn)

    if not ctx["topics"]:
        try:
            all_topics = conn.execute(
                "SELECT ten_tieng_anh, ten_tieng_viet FROM chu_de WHERE trang_thai = 'Hiện' ORDER BY ma_chu_de ASC LIMIT 6"
            ).fetchall()
            ctx["topics"] = [(str(r[0]), str(r[1])) for r in all_topics if r[0] or r[1]]
        except Exception:
            _safe_rollback(conn)

    if not ctx["topics"]:
        ctx["topics"] = [("Daily Life", "Cuộc sống hằng ngày")]

    try:
        c_row = conn.execute(
            "SELECT COUNT(*) FROM tham_gia WHERE ma_nguoi_dung = ?",
            (user_id,),
        ).fetchone()
        ctx["total_calls"] = int(c_row[0] or 0) if c_row else 0
    except Exception:
        _safe_rollback(conn)

    try:
        f_row = conn.execute(
            "SELECT COUNT(*) FROM ban_be WHERE (ma_nguoi_dung_a = ? OR ma_nguoi_dung_b = ?) AND trang_thai = 'Đang hoạt động'",
            (user_id, user_id),
        ).fetchone()
        ctx["total_friends"] = int(f_row[0] or 0) if f_row else 0
    except Exception:
        _safe_rollback(conn)

    return ctx


def _pick_target_type_for_user(ctx, exclude_types=None):
    excluded = set(exclude_types or ())
    order = ["practice_minutes", "completed_sessions", "unique_topics", "new_friends", "session_ratings"]
    if ctx["total_calls"] == 0:
        order = ["completed_sessions", "practice_minutes", "new_friends", "unique_topics", "session_ratings"]
    elif ctx["total_friends"] < 2:
        order = ["new_friends", "practice_minutes", "unique_topics", "completed_sessions", "session_ratings"]
    candidates = [t for t in order if t not in excluded]
    return candidates[0] if candidates else order[0]


def _scaled_target_value(target_type, ctx):
    lvl = (ctx.get("level") or "B1").upper()
    is_advanced = lvl in ("B2", "C1", "C2")
    is_experienced = (ctx.get("total_calls") or 0) >= 3
    if target_type == "practice_minutes":
        return 25 if is_advanced else (15 if is_experienced else 10)
    if target_type == "completed_sessions":
        return 4 if is_experienced else 2
    if target_type == "unique_topics":
        return 3 if is_experienced else 2
    if target_type == "new_friends":
        return 2 if ctx.get("total_friends", 0) >= 2 else 1
    return 2


def generate_personal_challenge(conn, user_id, exclude_types=None, exclude_titles=None):
    """Tạo sinh 1 thử thách cá nhân hóa theo hồ sơ & dữ liệu thật của chính tài khoản người dùng."""
    ctx = _build_user_profile_context(conn, user_id)
    target_type = _pick_target_type_for_user(ctx, exclude_types=exclude_types)
    target_val = _scaled_target_value(target_type, ctx)

    topics = ctx["topics"]
    topic_idx = (int(user_id or 0) + len(exclude_titles or ())) % len(topics)
    topic_en, topic_vi = topics[topic_idx]
    excluded_norm = {(t or "").strip().lower() for t in (exclude_titles or ())}

    ai_prompt = (
        f"Create 1 personalized weekly English speaking challenge for a LEATAL user with profile: "
        f"CEFR level={ctx['level']}, goal='{ctx['goal_vi']}', favorite topic='{topic_en}', "
        f"past calls={ctx['total_calls']}, current friends={ctx['total_friends']}. "
        f"The challenge MUST strictly measure LEATAL app feature target_type='{target_type}' with target_value={target_val}. "
        "Return a single JSON object with keys: title_en, title_vi, desc_en, desc_vi."
    )
    ai_obj = _call_gemini_json(ai_prompt)
    if isinstance(ai_obj, dict):
        t_en = (ai_obj.get("title_en") or "").strip()
        t_vi = (ai_obj.get("title_vi") or "").strip()
        d_en = (ai_obj.get("desc_en") or "").strip()
        d_vi = (ai_obj.get("desc_vi") or "").strip()
        if t_en and t_vi and t_en.lower() not in excluded_norm and not check_sensitive_flags(t_en, t_vi, d_en, d_vi):
            return {
                "ma_noi_dung": 0,
                "tieu_de_en": t_en,
                "tieu_de_vi": t_vi,
                "noi_dung_en": d_en,
                "noi_dung_vi": d_vi,
                "target_type": target_type,
                "target_value": target_val,
                "nguon": "ca_nhan_ai",
            }

    # Sinh động từ chính trình độ, chủ đề quan tâm & số liệu thật của user trong DB
    spec_templates = {
        "practice_minutes": (
            f"{target_val} min speaking on {topic_en} ({ctx['level']})",
            f"{target_val} phút luyện nói chủ đề {topic_vi} ({ctx['level']})",
            f"Practice at least {target_val} minutes in live 1-on-1 calls this week to match your {ctx['level']} level.",
            f"Dành ít nhất {target_val} phút gọi luyện nói 1-1 tuần này (phù hợp trình độ {ctx['level']} và mục tiêu {ctx['goal_vi']}).",
        ),
        "completed_sessions": (
            f"Complete {target_val} 1-on-1 calls on {topic_en}",
            f"Hoàn thành {target_val} phiên gọi 1-1 ({topic_vi})",
            f"Join {target_val} speaking calls of 30s+ this week to keep your {ctx['level']} speaking rhythm active.",
            f"Tham gia đủ {target_val} cuộc gọi luyện nói trên 30 giây trong tuần để giữ nhịp phản xạ trình độ {ctx['level']}.",
        ),
        "unique_topics": (
            f"Explore {target_val} speaking topics this week",
            f"Luyện nói qua {target_val} chủ đề khác nhau",
            f"Try {target_val} distinct topics in your calls this week, starting with {topic_en}.",
            f"Thử ghép cặp với {target_val} chủ đề khác nhau trong tuần này, gợi ý bắt đầu từ {topic_vi}.",
        ),
        "new_friends": (
            f"Connect with {target_val} new {ctx['level']} study friend" + ("s" if target_val > 1 else ""),
            f"Kết bạn với {target_val} người học mới tuần này",
            f"Make {target_val} new speaking partner connection" + ("s" if target_val > 1 else "") + " on LEATAL for regular calls.",
            f"Kết nối thêm {target_val} bạn học phù hợp trên LEATAL để chủ động gọi luyện nói cùng nhau.",
        ),
        "session_ratings": (
            f"Rate {target_val} speaking sessions this week",
            f"Đánh giá {target_val} phiên luyện nói tuần này",
            f"Submit {target_val} post-call ratings after your sessions to improve LEATAL matching.",
            f"Gửi {target_val} lượt đánh giá sao sau khi kết thúc cuộc gọi để hệ thống ghép cặp chuẩn hơn cho bạn.",
        ),
    }
    t_en, t_vi, d_en, d_vi = spec_templates[target_type]
    return {
        "ma_noi_dung": 0,
        "tieu_de_en": t_en,
        "tieu_de_vi": t_vi,
        "noi_dung_en": d_en,
        "noi_dung_vi": d_vi,
        "target_type": target_type,
        "target_value": target_val,
        "nguon": "ca_nhan_he_thong",
    }


def _build_challenge_draft(title_en, title_vi, desc_en, desc_vi, target_type, target_value, topic, sources):
    clean_en = (title_en or "").strip()
    clean_vi = (title_vi or "").strip()
    clean_desc_en = (desc_en or "").strip()
    clean_desc_vi = (desc_vi or "").strip()
    t_type = target_type if target_type in CHALLENGE_TARGET_TYPES else "practice_minutes"
    try:
        t_val = max(1, int(target_value or CHALLENGE_TARGET_TYPES[t_type]["default_target"]))
    except (TypeError, ValueError):
        t_val = CHALLENGE_TARGET_TYPES[t_type]["default_target"]
    flags = check_sensitive_flags(clean_en, clean_vi, clean_desc_en, clean_desc_vi)
    return {
        "loai_noi_dung": "challenge",
        "tieu_de_en": clean_en,
        "tieu_de_vi": clean_vi,
        "noi_dung_en": clean_desc_en,
        "noi_dung_vi": clean_desc_vi,
        "du_lieu_phu": {
            "badge": "Thử thách tuần này",
            "topic": (topic or "").strip(),
            "target_type": t_type,
            "target_value": t_val,
            "api_sources": sources,
            "canh_bao": flags,
        },
        "nguon": "api_goi_y",
        "trang_thai": "cho_duyet",
    }


def generate_challenge_drafts(topic="communication", count=4, exclude_titles=None, keyword=None):
    """Dành cho Kiểm duyệt viên tạo bản nháp chiến dịch thử thách chung từ API."""
    existing = {(t or "").strip().lower() for t in (exclude_titles or ())}
    focus = (keyword or topic or "communication").strip()
    drafts = []

    gemini_prompt = (
        f'Generate {count} realistic weekly English speaking challenges for 1-on-1 learners about "{focus}". '
        'Each challenge MUST use one target_type from: '
        '"practice_minutes", "completed_sessions", "unique_topics", "new_friends", "session_ratings". '
        'Return a JSON array of objects with keys: "title_en", "title_vi", "desc_en", "desc_vi", "target_type", "target_value".'
    )
    ai_items = _call_gemini_json(gemini_prompt)
    if isinstance(ai_items, list):
        for item in ai_items:
            if len(drafts) >= count:
                break
            if not isinstance(item, dict):
                continue
            t_en = (item.get("title_en") or "").strip()
            if not t_en or t_en.lower() in existing:
                continue
            existing.add(t_en.lower())
            drafts.append(
                _build_challenge_draft(
                    t_en,
                    item.get("title_vi"),
                    item.get("desc_en"),
                    item.get("desc_vi"),
                    item.get("target_type"),
                    item.get("target_value"),
                    focus,
                    ["gemini"],
                )
            )

    if len(drafts) >= count:
        return drafts

    templates = (
        (
            f"15 minutes of {focus} speaking",
            f"15 phút luyện nói chủ đề {focus}",
            f"Practice at least 15 minutes in 1-on-1 calls around {focus} this week.",
            f"Hoàn thành ít nhất 15 phút gọi luyện nói 1-1 xoay quanh {focus} trong tuần này.",
            "practice_minutes",
            15,
        ),
        (
            f"Complete 3 speaking calls ({focus})",
            f"Hoàn thành 3 phiên gọi 1-1 ({focus})",
            f"Complete 3 live speaking calls this week to build fluency on {focus}.",
            f"Tham gia đủ 3 phiên gọi luyện nói trực tiếp trong tuần về {focus}.",
            "completed_sessions",
            3,
        ),
        (
            "Speak across 2 different topics",
            "Luyện nói ở 2 chủ đề khác nhau",
            "Practice across 2 distinct speaking topics in your 1-on-1 calls.",
            "Thử ghép cặp với ít nhất 2 chủ đề luyện nói khác nhau trong tuần này.",
            "unique_topics",
            2,
        ),
        (
            "Connect with 2 new study partners",
            "Kết nối 2 bạn học mới trong tuần",
            "Add 2 compatible learners as friends on LEATAL to practice regularly.",
            "Kết bạn với 2 người học phù hợp trên LEATAL để duy trì lịch luyện nói.",
            "new_friends",
            2,
        ),
    )
    for t_en, t_vi, d_en, d_vi, t_type, t_val in templates:
        if len(drafts) >= count:
            break
        if t_en.lower() in existing:
            continue
        existing.add(t_en.lower())
        drafts.append(
            _build_challenge_draft(t_en, t_vi, d_en, d_vi, t_type, t_val, focus, ["leatal_features"])
        )
    return drafts


def compute_progress_since(conn, user_id, target_type, since_dt):
    """Chỉ tính tiến độ phát sinh SAU mốc since_dt (thời điểm bấm Tham gia)."""
    if not user_id or not since_dt:
        return 0

    if target_type in ("practice_minutes", "completed_sessions", "unique_topics"):
        try:
            rows = conn.execute(
                """
                SELECT p.ma_chu_de, p.thoi_diem_bat_dau, p.thoi_diem_ket_thuc,
                       COALESCE(p.thoi_luong_giay, 0) AS dur, p.trang_thai
                FROM tham_gia tg
                JOIN phien_luyen_tap p ON p.ma_phien = tg.ma_phien
                WHERE tg.ma_nguoi_dung = ?
                """,
                (user_id,),
            ).fetchall()
        except Exception:
            _safe_rollback(conn)
            return 0

        total_secs = 0
        sessions_cnt = 0
        topics = set()
        for row in rows:
            start_dt = _parse_dt_prefix(row[1])
            if not start_dt or start_dt < since_dt:
                continue
            status = str(row[4] or "").strip()
            if status in ("Đã từ chối", "Đang gọi"):
                continue

            dur = int(row[3] or 0)
            if dur <= 0 and row[2]:
                end_dt = _parse_dt_prefix(row[2])
                if end_dt and end_dt > start_dt:
                    dur = int((end_dt - start_dt).total_seconds())

            is_valid = status in ("Hoàn thành", "Đã kết thúc") and dur >= 30
            if not is_valid:
                continue
            if target_type == "practice_minutes":
                total_secs += dur
            elif target_type == "completed_sessions":
                sessions_cnt += 1
            elif target_type == "unique_topics":
                code = str(row[0] or "").strip()
                if code:
                    topics.add(code)

        if target_type == "practice_minutes":
            return int(total_secs // 60)
        if target_type == "completed_sessions":
            return sessions_cnt
        return len(topics)

    if target_type == "new_friends":
        try:
            rows = conn.execute(
                """
                SELECT ngay_phan_hoi
                FROM yeu_cau_ket_ban
                WHERE trang_thai = 'Chấp nhận'
                  AND (ma_nguoi_gui = ? OR ma_nguoi_nhan = ?)
                """,
                (user_id, user_id),
            ).fetchall()
        except Exception:
            _safe_rollback(conn)
            return 0
        return sum(1 for r in rows if (_parse_dt_prefix(r[0]) or datetime.min) >= since_dt)

    if target_type == "session_ratings":
        try:
            rows = conn.execute(
                "SELECT ngay_tao FROM danh_gia_phien WHERE ma_nguoi_danh_gia = ?",
                (user_id,),
            ).fetchall()
        except Exception:
            _safe_rollback(conn)
            return 0
        return sum(1 for r in rows if (_parse_dt_prefix(r[0]) or datetime.min) >= since_dt)

    return 0


def _push_challenge_completed_notif(conn, user_id, title_vi, target_id, tuan_iso):
    if not user_id:
        return
    try:
        pk_def = "SERIAL PRIMARY KEY" if _is_pg(conn) else "INTEGER PRIMARY KEY AUTOINCREMENT"
        conn.execute(f"""
            CREATE TABLE IF NOT EXISTS thong_bao (
                ma_thong_bao {pk_def},
                ma_nguoi_nhan INTEGER NOT NULL,
                loai_thong_bao TEXT NOT NULL,
                tieu_de TEXT NOT NULL,
                noi_dung TEXT NOT NULL,
                lien_ket TEXT,
                ma_doi_tuong INTEGER,
                da_doc INTEGER NOT NULL DEFAULT 0,
                ngay_tao TEXT NOT NULL
            )
        """)
        conn.execute(
            """
            INSERT INTO thong_bao (ma_nguoi_nhan, loai_thong_bao, tieu_de, noi_dung, lien_ket, ma_doi_tuong, da_doc, ngay_tao)
            VALUES (?, 'system', ?, ?, '/account/home', ?, 0, ?)
            """,
            (
                user_id,
                f"Hoàn thành thử thách tuần ({tuan_iso})",
                f'Bạn đã hoàn thành mục tiêu "{title_vi}" trong tuần này. Hãy tiếp tục duy trì nhé!',
                target_id or None,
                _now_str(),
            ),
        )
    except Exception:
        _safe_rollback(conn)


def _get_pinned_moderator_challenge(conn, today=None):
    target_day = (today or _today_str())[:10]
    try:
        cur = conn.execute(
            f"""
            SELECT {CONTENT_SELECT_SQL}
            FROM noi_dung_trang_chu
            WHERE trang_thai = 'da_duyet' AND loai_noi_dung = 'challenge'
              AND (ngay_bat_dau != '' OR ngay_ket_thuc != '')
            ORDER BY ngay_cap_nhat DESC, ma_noi_dung DESC
            LIMIT 20
            """
        )
        for row in cur.fetchall():
            item = _row_to_dict(row)
            if _is_active_today(item, target_day):
                return item
    except Exception:
        _safe_rollback(conn)
    return None


def _row_to_challenge_payload(row_dict):
    return {
        "ma_tham_gia": row_dict["ma_tham_gia"],
        "ma_noi_dung": row_dict["ma_noi_dung"],
        "tieu_de_en": row_dict["tieu_de_en"],
        "tieu_de_vi": row_dict["tieu_de_vi"],
        "noi_dung_en": row_dict["noi_dung_en"],
        "noi_dung_vi": row_dict["noi_dung_vi"],
        "target_type": row_dict["target_type"],
        "target_value": row_dict["target_value"],
        "nguon": row_dict["nguon"],
    }


def _fetch_user_row_by_id(conn, ma_tham_gia, user_id):
    row = conn.execute(
        """
        SELECT ma_tham_gia, ma_nguoi_dung, ma_noi_dung, tuan_iso,
               tieu_de_en, tieu_de_vi, noi_dung_en, noi_dung_vi,
               target_type, target_value, nguon, trang_thai,
               ngay_tham_gia, ngay_hoan_thanh
        FROM tham_gia_thu_thach
        WHERE ma_tham_gia = ? AND ma_nguoi_dung = ?
        """,
        (ma_tham_gia, user_id),
    ).fetchone()
    if not row:
        return None
    keys = (
        "ma_tham_gia", "ma_nguoi_dung", "ma_noi_dung", "tuan_iso",
        "tieu_de_en", "tieu_de_vi", "noi_dung_en", "noi_dung_vi",
        "target_type", "target_value", "nguon", "trang_thai",
        "ngay_tham_gia", "ngay_hoan_thanh",
    )
    return {k: row[i] for i, k in enumerate(keys)}


def _insert_personal_row(conn, user_id, tuan_iso, ch_data, trang_thai="dang_chon", ngay_tham_gia=""):
    conn.execute(
        """
        INSERT INTO tham_gia_thu_thach (
            ma_nguoi_dung, ma_noi_dung, tuan_iso,
            tieu_de_en, tieu_de_vi, noi_dung_en, noi_dung_vi,
            target_type, target_value, nguon,
            trang_thai, ngay_tham_gia, ngay_hoan_thanh
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '')
        """,
        (
            user_id,
            int(ch_data.get("ma_noi_dung") or 0),
            tuan_iso,
            ch_data["tieu_de_en"],
            ch_data["tieu_de_vi"],
            ch_data["noi_dung_en"],
            ch_data["noi_dung_vi"],
            ch_data["target_type"],
            int(ch_data["target_value"] or 15),
            ch_data.get("nguon") or "ca_nhan_he_thong",
            trang_thai,
            ngay_tham_gia,
        ),
    )
    conn.commit()
    row = conn.execute(
        """
        SELECT ma_tham_gia FROM tham_gia_thu_thach
        WHERE ma_nguoi_dung = ? AND tuan_iso = ?
        ORDER BY ma_tham_gia DESC LIMIT 1
        """,
        (user_id, tuan_iso),
    ).fetchone()
    return _fetch_user_row_by_id(conn, row[0], user_id) if row else None


def _build_state_from_row(conn, user_id, row_dict, monday_dt, tuan_iso, days_left):
    t_type = row_dict["target_type"] if row_dict["target_type"] in CHALLENGE_TARGET_TYPES else "practice_minutes"
    spec = CHALLENGE_TARGET_TYPES[t_type]
    try:
        t_val = max(1, int(row_dict["target_value"] or spec["default_target"]))
    except (TypeError, ValueError):
        t_val = spec["default_target"]

    joined = row_dict["trang_thai"] in ("dang_lam", "da_hoan_thanh")
    current_val = 0
    percent = 0
    is_completed = row_dict["trang_thai"] == "da_hoan_thanh"

    if joined:
        join_dt = _parse_dt_prefix(row_dict["ngay_tham_gia"]) or monday_dt
        since_dt = join_dt if join_dt > monday_dt else monday_dt
        current_val = compute_progress_since(conn, user_id, t_type, since_dt)
        percent = min(100, int(round((current_val / t_val) * 100))) if t_val > 0 else 0

        if not is_completed and current_val >= t_val:
            is_completed = True
            try:
                conn.execute(
                    "UPDATE tham_gia_thu_thach SET trang_thai = 'da_hoan_thanh', ngay_hoan_thanh = ? WHERE ma_tham_gia = ?",
                    (_now_str(), row_dict["ma_tham_gia"]),
                )
                _push_challenge_completed_notif(
                    conn,
                    user_id,
                    row_dict["tieu_de_vi"] or row_dict["tieu_de_en"],
                    row_dict["ma_noi_dung"] or row_dict["ma_tham_gia"],
                    tuan_iso,
                )
                conn.commit()
            except Exception:
                _safe_rollback(conn)

        if is_completed:
            current_val = max(current_val, t_val)
            percent = 100

    completed_weeks = 0
    try:
        cnt = conn.execute(
            "SELECT COUNT(*) FROM tham_gia_thu_thach WHERE ma_nguoi_dung = ? AND trang_thai = 'da_hoan_thanh'",
            (user_id,),
        ).fetchone()
        completed_weeks = int(cnt[0] or 0) if cnt else 0
    except Exception:
        _safe_rollback(conn)

    return {
        "ma_tham_gia": row_dict["ma_tham_gia"],
        "ma_noi_dung": row_dict["ma_noi_dung"],
        "tuan_iso": tuan_iso,
        "days_left": days_left,
        "joined": joined,
        "completed": is_completed,
        "target_type": t_type,
        "target_value": t_val,
        "current_value": current_val,
        "percent": percent,
        "unit_vi": spec["unit_vi"],
        "unit_en": spec["unit_en"],
        "nguon": row_dict["nguon"],
        "completed_weeks_count": completed_weeks,
        "has_other_challenges": True,
        "challenge": _row_to_challenge_payload(row_dict),
    }


def _select_active_user_row(conn, user_id, tuan_iso, today=None):
    rows = conn.execute(
        """
        SELECT ma_tham_gia, ma_noi_dung, tieu_de_en, trang_thai
        FROM tham_gia_thu_thach
        WHERE ma_nguoi_dung = ? AND tuan_iso = ?
          AND trang_thai IN ('dang_lam', 'dang_chon', 'da_hoan_thanh')
        ORDER BY CASE
            WHEN trang_thai = 'dang_lam' THEN 0
            WHEN trang_thai = 'dang_chon' THEN 1
            ELSE 2
        END, ma_tham_gia DESC
        """,
        (user_id, tuan_iso),
    ).fetchall()

    # Nếu chưa có dòng dang_lam hay dang_chon (hoặc mới chỉ có bản ghi cũ thiếu tiêu đề), cấp/đồng bộ bản ghi cá nhân hóa
    for r in rows:
        if r[2]:
            return _fetch_user_row_by_id(conn, r[0], user_id)
        if r[1]:
            item = get_content_item(conn, r[1])
            if item:
                meta = item.get("meta") or {}
                t_type = meta.get("target_type") if meta.get("target_type") in CHALLENGE_TARGET_TYPES else "practice_minutes"
                t_val = int(meta.get("target_value") or CHALLENGE_TARGET_TYPES[t_type]["default_target"])
                conn.execute(
                    """
                    UPDATE tham_gia_thu_thach
                    SET tieu_de_en = ?, tieu_de_vi = ?, noi_dung_en = ?, noi_dung_vi = ?,
                        target_type = ?, target_value = ?, nguon = 'kiem_duyet'
                    WHERE ma_tham_gia = ?
                    """,
                    (
                        item["tieu_de_en"],
                        item["tieu_de_vi"],
                        item["noi_dung_en"],
                        item["noi_dung_vi"],
                        t_type,
                        t_val,
                        r[0],
                    ),
                )
                conn.commit()
                return _fetch_user_row_by_id(conn, r[0], user_id)

    # Nếu Moderator có ghim thử thách chiến dịch cho hôm nay -> dùng làm lựa chọn ban đầu cho user mới
    pinned = _get_pinned_moderator_challenge(conn, today)
    if pinned:
        meta = pinned.get("meta") or {}
        t_type = meta.get("target_type") if meta.get("target_type") in CHALLENGE_TARGET_TYPES else "practice_minutes"
        t_val = int(meta.get("target_value") or CHALLENGE_TARGET_TYPES[t_type]["default_target"])
        return _insert_personal_row(
            conn,
            user_id,
            tuan_iso,
            {
                "ma_noi_dung": pinned["ma_noi_dung"],
                "tieu_de_en": pinned["tieu_de_en"],
                "tieu_de_vi": pinned["tieu_de_vi"],
                "noi_dung_en": pinned["noi_dung_en"],
                "noi_dung_vi": pinned["noi_dung_vi"],
                "target_type": t_type,
                "target_value": t_val,
                "nguon": "kiem_duyet",
            },
            trang_thai="dang_chon",
        )

    # Tự động sinh thử thách cá nhân hóa từ hồ sơ thật của user trong DB
    personal = generate_personal_challenge(conn, user_id)
    return _insert_personal_row(conn, user_id, tuan_iso, personal, trang_thai="dang_chon")


def get_user_challenge_view(conn, user_id, today=None):
    """Điểm vào chính cho /account/home: trả về thử thách cá nhân và state tiến độ của user."""
    ensure_weekly_challenge_schema(conn)
    tuan_iso, monday_dt, days_left = _week_bounds(today)

    if not user_id:
        fallback = generate_personal_challenge(conn, None)
        return {
            "challenge": fallback,
            "state": {
                "ma_tham_gia": 0,
                "ma_noi_dung": 0,
                "tuan_iso": tuan_iso,
                "days_left": days_left,
                "joined": False,
                "completed": False,
                "target_type": fallback["target_type"],
                "target_value": fallback["target_value"],
                "current_value": 0,
                "percent": 0,
                "unit_vi": CHALLENGE_TARGET_TYPES[fallback["target_type"]]["unit_vi"],
                "unit_en": CHALLENGE_TARGET_TYPES[fallback["target_type"]]["unit_en"],
                "nguon": fallback["nguon"],
                "completed_weeks_count": 0,
                "has_other_challenges": True,
                "challenge": fallback,
            },
        }

    row_dict = _select_active_user_row(conn, user_id, tuan_iso, today=today)
    state = _build_state_from_row(conn, user_id, row_dict, monday_dt, tuan_iso, days_left)
    return {"challenge": state["challenge"], "state": state}


def perform_challenge_action(conn, user_id, ma_tham_gia=0, ma_noi_dung=0, action="join", today=None):
    """Xử lý hành động Tham gia, Hủy tham gia hoặc Sinh thử thách cá nhân khác cho user."""
    ensure_weekly_challenge_schema(conn)
    tuan_iso, monday_dt, days_left = _week_bounds(today)

    row_dict = _fetch_user_row_by_id(conn, ma_tham_gia, user_id) if ma_tham_gia else None
    if not row_dict:
        row_dict = _select_active_user_row(conn, user_id, tuan_iso, today=today)

    if action == "next":
        prev_rows = conn.execute(
            "SELECT target_type, tieu_de_en FROM tham_gia_thu_thach WHERE ma_nguoi_dung = ? AND tuan_iso = ?",
            (user_id, tuan_iso),
        ).fetchall()
        exclude_types = [r[0] for r in prev_rows if r[0]]
        exclude_titles = [r[1] for r in prev_rows if r[1]]
        if len(exclude_types) >= len(CHALLENGE_TARGET_TYPES):
            exclude_types = [row_dict["target_type"]] if row_dict else []

        conn.execute(
            "DELETE FROM tham_gia_thu_thach WHERE ma_nguoi_dung = ? AND tuan_iso = ? AND trang_thai = 'dang_chon'",
            (user_id, tuan_iso),
        )
        personal = generate_personal_challenge(
            conn,
            user_id,
            exclude_types=exclude_types,
            exclude_titles=exclude_titles,
        )
        new_row = _insert_personal_row(conn, user_id, tuan_iso, personal, trang_thai="dang_chon")
        return _build_state_from_row(conn, user_id, new_row, monday_dt, tuan_iso, days_left)

    if action == "leave":
        if row_dict and row_dict["trang_thai"] == "dang_lam":
            conn.execute(
                "UPDATE tham_gia_thu_thach SET trang_thai = 'dang_chon', ngay_tham_gia = '' WHERE ma_tham_gia = ?",
                (row_dict["ma_tham_gia"],),
            )
            conn.commit()
            row_dict = _fetch_user_row_by_id(conn, row_dict["ma_tham_gia"], user_id)
        return _build_state_from_row(conn, user_id, row_dict, monday_dt, tuan_iso, days_left)

    # action == "join"
    if row_dict and row_dict["trang_thai"] == "dang_chon":
        conn.execute(
            "UPDATE tham_gia_thu_thach SET trang_thai = 'dang_lam', ngay_tham_gia = ? WHERE ma_tham_gia = ?",
            (_now_str(), row_dict["ma_tham_gia"]),
        )
        conn.commit()
        row_dict = _fetch_user_row_by_id(conn, row_dict["ma_tham_gia"], user_id)
    elif not row_dict:
        personal = generate_personal_challenge(conn, user_id)
        row_dict = _insert_personal_row(
            conn,
            user_id,
            tuan_iso,
            personal,
            trang_thai="dang_lam",
            ngay_tham_gia=_now_str(),
        )
    return _build_state_from_row(conn, user_id, row_dict, monday_dt, tuan_iso, days_left)

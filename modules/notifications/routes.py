from datetime import datetime, timedelta
from functools import wraps
from flask import Blueprint, render_template, request, redirect, url_for, session, jsonify
from core.database import get_db

notifications_bp = Blueprint("notifications", __name__, url_prefix="/notifications")


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("account.login"))
        return f(*args, **kwargs)
    return decorated


def ensure_notification_schema(conn, uid=None):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS thong_bao (
            ma_thong_bao INTEGER PRIMARY KEY AUTOINCREMENT,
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
    conn.commit()

    if uid:
        cnt = conn.execute(
            "SELECT COUNT(*) FROM thong_bao WHERE ma_nguoi_nhan = ?", (uid,)
        ).fetchone()[0]
        if cnt == 0:
            now = datetime.now()
            samples = [
                (
                    uid, "support",
                    "Yêu cầu hỗ trợ lỗi Micro đã có phản hồi",
                    "Đội ngũ kỹ thuật vừa trả lời yêu cầu của bạn.",
                    "/account/settings", None, 0,
                    (now - timedelta(minutes=15)).strftime("%Y-%m-%d %H:%M:%S")
                ),
                (
                    uid, "report",
                    "Báo cáo vi phạm của bạn đã được xử lý",
                    "Cảm ơn bạn đã góp phần giữ cộng đồng an toàn.",
                    "/account/history", None, 0,
                    (now - timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S")
                ),
                (
                    uid, "friend_request",
                    "Khánh Linh • B1 đã gửi lời mời kết bạn.",
                    "Chủ đề chung: Daily Life, Technology",
                    "/connect/friends?tab=received", 4, 1,
                    (now - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
                ),
                (
                    uid, "friend_accept",
                    "Minh Khang • B1 đã chấp nhận lời mời kết bạn.",
                    "Giờ bạn có thể mời gọi luyện nói 1-1 cùng nhau.",
                    "/connect/friends", 5, 1,
                    (now - timedelta(days=2)).strftime("%Y-%m-%d %H:%M:%S")
                ),
                (
                    uid, "security",
                    "Phát hiện đăng nhập mới",
                    "Tài khoản vừa đăng nhập trên Chrome (Windows).",
                    "/account/security", None, 1,
                    (now - timedelta(days=3)).strftime("%Y-%m-%d %H:%M:%S")
                ),
            ]
            conn.executemany("""
                INSERT INTO thong_bao (
                    ma_nguoi_nhan, loai_thong_bao, tieu_de, noi_dung,
                    lien_ket, ma_doi_tuong, da_doc, ngay_tao
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, samples)
            conn.commit()


def format_relative_time(dt_str):
    try:
        dt = datetime.strptime(dt_str, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return dt_str
    diff = datetime.now() - dt
    secs = int(diff.total_seconds())
    if secs < 60:
        return "Vừa xong"
    if secs < 3600:
        return f"{secs // 60} phút trước"
    if secs < 86400:
        return f"{secs // 3600} giờ trước"
    days = secs // 86400
    if days == 1:
        return "Hôm qua"
    return f"{days} ngày trước"


@notifications_bp.route("/")
@login_required
def list_view():
    uid = session["user_id"]
    filter_tab = request.args.get("tab", "all")
    conn = get_db()
    ensure_notification_schema(conn, uid)

    user = conn.execute("SELECT * FROM nguoi_dung WHERE ma_nguoi_dung = ?", (uid,)).fetchone()
    rows = conn.execute("""
        SELECT * FROM thong_bao
        WHERE ma_nguoi_nhan = ?
        ORDER BY ma_thong_bao DESC
    """, (uid,)).fetchall()
    conn.close()

    items = []
    unread_count = 0
    for r in rows:
        if r["da_doc"] == 0:
            unread_count += 1
        item = dict(r)
        item["time_ago"] = format_relative_time(r["ngay_tao"])
        items.append(item)

    if filter_tab == "unread":
        filtered = [x for x in items if x["da_doc"] == 0]
    else:
        filtered = items

    return render_template(
        "notifications/index.html",
        current_user=user,
        notifications=filtered,
        total_count=len(items),
        unread_count=unread_count,
        filter_tab=filter_tab
    )


@notifications_bp.route("/api/list", methods=["GET"])
@login_required
def api_list():
    uid = session["user_id"]
    conn = get_db()
    ensure_notification_schema(conn, uid)

    rows = conn.execute("""
        SELECT * FROM thong_bao
        WHERE ma_nguoi_nhan = ?
        ORDER BY ma_thong_bao DESC
        LIMIT 20
    """, (uid,)).fetchall()
    conn.close()

    items = []
    unread_count = 0
    for r in rows:
        if r["da_doc"] == 0:
            unread_count += 1
        items.append({
            "id": r["ma_thong_bao"],
            "type": r["loai_thong_bao"],
            "title": r["tieu_de"],
            "body": r["noi_dung"],
            "link": r["lien_ket"] or "#",
            "target_id": r["ma_doi_tuong"],
            "is_read": bool(r["da_doc"]),
            "time_ago": format_relative_time(r["ngay_tao"])
        })

    return jsonify({"ok": True, "unread_count": unread_count, "items": items})


@notifications_bp.route("/api/mark-read", methods=["POST"])
@login_required
def api_mark_read():
    uid = session["user_id"]
    data = request.get_json(silent=True) or {}
    notif_id = data.get("id")

    conn = get_db()
    ensure_notification_schema(conn, uid)
    if notif_id == "all" or not notif_id:
        conn.execute("UPDATE thong_bao SET da_doc = 1 WHERE ma_nguoi_nhan = ?", (uid,))
    else:
        conn.execute(
            "UPDATE thong_bao SET da_doc = 1 WHERE ma_thong_bao = ? AND ma_nguoi_nhan = ?",
            (int(notif_id), uid)
        )
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


@notifications_bp.route("/api/friend-action", methods=["POST"])
@login_required
def api_friend_action():
    uid = session["user_id"]
    data = request.get_json(silent=True) or {}
    notif_id = int(data.get("notif_id") or 0)
    decision = data.get("decision")  # 'accept' hoặc 'reject'
    sender_id = int(data.get("sender_id") or 0)

    conn = get_db()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    if sender_id and sender_id != uid:
        req_row = conn.execute("""
            SELECT ma_loi_moi FROM yeu_cau_ket_ban
            WHERE ma_nguoi_gui = ? AND ma_nguoi_nhan = ? AND trang_thai = 'Chờ phản hồi'
            ORDER BY ma_loi_moi DESC LIMIT 1
        """, (sender_id, uid)).fetchone()

        if decision == "accept":
            if req_row:
                conn.execute(
                    "UPDATE yeu_cau_ket_ban SET trang_thai = 'Đã chấp nhận', ngay_phan_hoi = ? WHERE ma_loi_moi = ?",
                    (now_str, req_row["ma_loi_moi"])
                )
            u_a, u_b = min(uid, sender_id), max(uid, sender_id)
            exists = conn.execute(
                "SELECT ma_quan_he FROM ban_be WHERE ma_nguoi_dung_a = ? AND ma_nguoi_dung_b = ?",
                (u_a, u_b)
            ).fetchone()
            if not exists:
                cur = conn.cursor()
                cur.execute(
                    "INSERT INTO ban_be (ma_nguoi_dung_a, ma_nguoi_dung_b, trang_thai) VALUES (?, ?, 'Đang hoạt động')",
                    (u_a, u_b)
                )
                rel_id = cur.lastrowid
                cur.execute("INSERT OR IGNORE INTO cuoc_tro_chuyen (ma_quan_he, ngay_tao) VALUES (?, ?)", (rel_id, now_str))
            else:
                conn.execute("UPDATE ban_be SET trang_thai = 'Đang hoạt động' WHERE ma_quan_he = ?", (exists["ma_quan_he"],))
        elif decision == "reject" and req_row:
            conn.execute(
                "UPDATE yeu_cau_ket_ban SET trang_thai = 'Đã từ chối', ngay_phan_hoi = ? WHERE ma_loi_moi = ?",
                (now_str, req_row["ma_loi_moi"])
            )

    if notif_id:
        new_type = "friend_accept" if decision == "accept" else "info"
        conn.execute(
            "UPDATE thong_bao SET da_doc = 1, loai_thong_bao = ? WHERE ma_thong_bao = ? AND ma_nguoi_nhan = ?",
            (new_type, notif_id, uid)
        )

    conn.commit()
    conn.close()
    return jsonify({"ok": True})
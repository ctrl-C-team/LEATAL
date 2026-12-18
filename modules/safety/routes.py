import hashlib
from datetime import datetime
from functools import wraps
from flask import Blueprint, render_template, request, redirect, url_for, session, flash
from core.database import get_db, USE_POSTGRES

safety_bp = Blueprint("safety", __name__, url_prefix="/safety")


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("account.login"))
        return f(*args, **kwargs)
    return decorated


def ensure_safety_schema(conn, uid=None):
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

    if USE_POSTGRES:
        chan_cols = {
            r[0]
            for r in conn.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'chan'"
            ).fetchall()
        }
        bc_cols = {
            r[0]
            for r in conn.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'bao_cao_vi_pham'"
            ).fetchall()
        }
    else:
        chan_cols = {r[1] for r in conn.execute("PRAGMA table_info(chan)").fetchall()}
        bc_cols = {r[1] for r in conn.execute("PRAGMA table_info(bao_cao_vi_pham)").fetchall()}

    if "nguon_chan" not in chan_cols:
        conn.execute("ALTER TABLE chan ADD COLUMN nguon_chan TEXT DEFAULT 'Từ phiên gọi 1-1'")
    if "ma_nguoi_bi_bao_cao" not in bc_cols:
        conn.execute("ALTER TABLE bao_cao_vi_pham ADD COLUMN ma_nguoi_bi_bao_cao INTEGER")
    conn.commit()


@safety_bp.route("/", methods=["GET", "POST"])
@login_required
def center():
    uid = session["user_id"]
    section = request.args.get("section", "overview")
    status_filter = request.args.get("status", "all")
    q = request.args.get("q", "").strip().lower()

    conn = get_db()
    ensure_safety_schema(conn, uid)
    user = conn.execute("SELECT * FROM nguoi_dung WHERE ma_nguoi_dung = ?", (uid,)).fetchone()

    if request.method == "POST":
        action = request.form.get("action")

        if action == "create_report":
            partner_name = (request.form.get("ten_doi_tac") or "").strip() or "Người học LEATAL"
            partner_lvl = (request.form.get("trinh_do_doi_tac") or "B1").strip()
            source = (request.form.get("nguon_vi_pham") or "Từ phiên gọi 1-1").strip()
            reason = (request.form.get("tieu_de_vi_pham") or "").strip()
            desc = (request.form.get("mo_ta_chi_tiet") or "").strip()

            if not reason:
                flash("Vui lòng chọn hoặc nhập nội dung vi phạm.", "danger")
            else:
                cur = conn.cursor()
                today_str = datetime.now().strftime("%d/%m/%Y")
                now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                default_reply = "Báo cáo đã được tiếp nhận và bảo mật danh tính. Hệ thống sẽ phản hồi trong vòng 24 giờ."

                # Dò ID người bị báo cáo theo tên hiển thị hoặc username
                target_uid = None
                raw_target_uid = (request.form.get("ma_nguoi_bi_bao_cao") or "").strip()
                if raw_target_uid.isdigit():
                    target_uid = int(raw_target_uid)
                elif partner_name and partner_name != "Người học LEATAL":
                    found = cur.execute(
                        """
                        SELECT ma_nguoi_dung FROM nguoi_dung
                        WHERE LOWER(COALESCE(ten_hien_thi, '')) = LOWER(?)
                           OR LOWER(COALESCE(username, '')) = LOWER(?)
                        LIMIT 1
                        """,
                        (partner_name, partner_name),
                    ).fetchone()
                    target_uid = found["ma_nguoi_dung"] if found else None

                if USE_POSTGRES:
                    row = cur.execute("""
                        INSERT INTO bao_cao_vi_pham (
                            ma_hien_thi, ma_nguoi_bao_cao, ma_nguoi_bi_bao_cao, ten_doi_tac, trinh_do_doi_tac,
                            nguon_vi_pham, tieu_de_vi_pham, mo_ta_chi_tiet,
                            trang_thai, phan_hoi_xu_ly, ngay_gui
                        ) VALUES ('#RP-NEW', ?, ?, ?, ?, ?, ?, ?, 'Đang xem xét', ?, ?)
                        RETURNING ma_bao_cao
                    """, (
                        uid, target_uid, partner_name, partner_lvl, source, reason, desc,
                        default_reply, today_str
                    )).fetchone()
                    new_id = row[0] if row else None
                else:
                    cur.execute("""
                        INSERT INTO bao_cao_vi_pham (
                            ma_hien_thi, ma_nguoi_bao_cao, ma_nguoi_bi_bao_cao, ten_doi_tac, trinh_do_doi_tac,
                            nguon_vi_pham, tieu_de_vi_pham, mo_ta_chi_tiet,
                            trang_thai, phan_hoi_xu_ly, ngay_gui
                        ) VALUES ('#RP-NEW', ?, ?, ?, ?, ?, ?, ?, 'Đang xem xét', ?, ?)
                    """, (
                        uid, target_uid, partner_name, partner_lvl, source, reason, desc,
                        default_reply, today_str
                    ))
                    new_id = cur.lastrowid

                if new_id:
                    code_id = f"#RP-{1042 + int(new_id)}"
                    cur.execute(
                        "UPDATE bao_cao_vi_pham SET ma_hien_thi = ? WHERE ma_bao_cao = ?",
                        (code_id, new_id)
                    )

                    # Tự động đẩy thẳng vào hàng chờ kiểm duyệt của Moderator
                    ev_hash = hashlib.sha256(f"{code_id}-{desc}".encode()).hexdigest()
                    sla_mins = 45 if "1-1" in source else 120
                    try:
                        if USE_POSTGRES:
                            cur.execute("""
                                INSERT INTO hang_cho_vi_pham (
                                    ma_ho_so, nguon_phat_sinh, ma_nguoi_bi_bao_cao, ten_doi_tuong, trinh_do,
                                    tien_su, ly_do, so_bao_cao_gop, han_sla_phut, trang_thai, so_mod_dong_thuan,
                                    sha256_bang_chung, ghi_chu_xu_ly, ngay_tao
                                )
                                VALUES (?, ?, ?, ?, ?, 'Chưa có', ?, 1, ?, 'Chờ xử lý', 0, ?, '', ?)
                                ON CONFLICT (ma_ho_so) DO NOTHING
                            """, (
                                code_id, source, target_uid, partner_name, partner_lvl,
                                reason, sla_mins, ev_hash, now_str
                            ))
                        else:
                            cur.execute("""
                                INSERT OR IGNORE INTO hang_cho_vi_pham (
                                    ma_ho_so, nguon_phat_sinh, ma_nguoi_bi_bao_cao, ten_doi_tuong, trinh_do,
                                    tien_su, ly_do, so_bao_cao_gop, han_sla_phut, trang_thai, so_mod_dong_thuan,
                                    sha256_bang_chung, ghi_chu_xu_ly, ngay_tao
                                )
                                VALUES (?, ?, ?, ?, ?, 'Chưa có', ?, 1, ?, 'Chờ xử lý', 0, ?, '', ?)
                            """, (
                                code_id, source, target_uid, partner_name, partner_lvl,
                                reason, sla_mins, ev_hash, now_str
                            ))
                    except Exception as exc:
                        print(f"[AUTO_QUEUE ERROR] {code_id}: {exc}", flush=True)

                conn.commit()
                flash("Đã gửi báo cáo vi phạm thành công! Chúng tôi sẽ xử lý trong vòng 24 giờ.", "success")
            conn.close()
            return redirect(url_for("safety.center", section="reports"))

        elif action == "create_ticket":
            category = (request.form.get("danh_muc") or "Lỗi kỹ thuật").strip()
            title = (request.form.get("tieu_de") or "").strip()
            body = (request.form.get("noi_dung") or "").strip()
            if not title or not body:
                flash("Vui lòng nhập đầy đủ tiêu đề và nội dung yêu cầu hỗ trợ.", "danger")
            else:
                cur = conn.cursor()
                today_str = datetime.now().strftime("%d/%m/%Y")
                default_reply = "Yêu cầu của bạn đã được chuyển tới bộ phận hỗ trợ kỹ thuật LEATAL."

                if USE_POSTGRES:
                    row = cur.execute("""
                        INSERT INTO phieu_ho_tro (
                            ma_hien_thi, ma_nguoi_gui, danh_muc, tieu_de,
                            noi_dung, trang_thai, phan_hoi_ky_thuat, ngay_gui
                        ) VALUES ('#SP-NEW', ?, ?, ?, ?, 'Đang xử lý', ?, ?)
                        RETURNING ma_phieu
                    """, (
                        uid, category, title, body, default_reply, today_str
                    )).fetchone()
                    tid = row[0] if row else None
                else:
                    cur.execute("""
                        INSERT INTO phieu_ho_tro (
                            ma_hien_thi, ma_nguoi_gui, danh_muc, tieu_de,
                            noi_dung, trang_thai, phan_hoi_ky_thuat, ngay_gui
                        ) VALUES ('#SP-NEW', ?, ?, ?, ?, 'Đang xử lý', ?, ?)
                    """, (
                        uid, category, title, body, default_reply, today_str
                    ))
                    tid = cur.lastrowid

                if tid:
                    cur.execute(
                        "UPDATE phieu_ho_tro SET ma_hien_thi = ? WHERE ma_phieu = ?",
                        (f"#SP-{208 + int(tid)}", tid)
                    )

                conn.commit()
                flash("Đã gửi yêu cầu hỗ trợ thành công!", "success")
            conn.close()
            return redirect(url_for("safety.center", section="support"))

        elif action == "unblock_user":
            block_id = int(request.form.get("block_id") or 0)
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            conn.execute(
                "UPDATE chan SET ngay_bo_chan = ? WHERE ma_chan = ? AND ma_nguoi_chan = ?",
                (now_str, block_id, uid)
            )
            conn.commit()
            flash("Đã bỏ chặn người dùng.", "success")
            conn.close()
            return redirect(url_for("safety.center", section="blocked"))

    all_reports = conn.execute("""
        SELECT * FROM bao_cao_vi_pham
        WHERE ma_nguoi_bao_cao = ?
        ORDER BY ma_bao_cao DESC
    """, (uid,)).fetchall()

    all_tickets = conn.execute("""
        SELECT * FROM phieu_ho_tro
        WHERE ma_nguoi_gui = ?
        ORDER BY ma_phieu DESC
    """, (uid,)).fetchall()

    blocked_users = conn.execute("""
        SELECT c.ma_chan, c.ngay_chan, COALESCE(c.nguon_chan, 'Từ phiên gọi 1-1') AS nguon_chan,
               u.ten_hien_thi, u.username, u.ma_trinh_do, u.anh_dai_dien
        FROM chan c
        JOIN nguoi_dung u ON u.ma_nguoi_dung = c.ma_nguoi_bi_chan
        WHERE c.ma_nguoi_chan = ? AND c.ngay_bo_chan IS NULL
        ORDER BY c.ma_chan DESC
    """, (uid,)).fetchall()

    recent_partners = conn.execute("""
        SELECT DISTINCT u.ten_hien_thi, u.ma_trinh_do
        FROM tham_gia tg1
        JOIN tham_gia tg2 ON tg1.ma_phien = tg2.ma_phien AND tg2.ma_nguoi_dung != ?
        JOIN nguoi_dung u ON u.ma_nguoi_dung = tg2.ma_nguoi_dung
        WHERE tg1.ma_nguoi_dung = ?
        LIMIT 10
    """, (uid, uid)).fetchall()

    conn.close()

    count_rp_all = len(all_reports)
    count_rp_review = sum(1 for r in all_reports if r["trang_thai"] == "Đang xem xét")
    count_rp_done = sum(1 for r in all_reports if r["trang_thai"] == "Đã xử lý")
    count_sp_replied = sum(1 for t in all_tickets if t["trang_thai"] == "Đã phản hồi")

    filtered_reports = all_reports
    if status_filter == "review":
        filtered_reports = [r for r in filtered_reports if r["trang_thai"] == "Đang xem xét"]
    elif status_filter == "done":
        filtered_reports = [r for r in filtered_reports if r["trang_thai"] == "Đã xử lý"]

    if q:
        filtered_reports = [
            r for r in filtered_reports
            if q in r["ma_hien_thi"].lower()
            or q in r["tieu_de_vi_pham"].lower()
            or q in r["ten_doi_tac"].lower()
        ]

    faq_items = [
        {
            "cat": "Luyện nói 1-1",
            "q": "Làm sao để báo cáo vi phạm mà không làm ngắt cuộc gọi 1-1?",
            "a": "Trong phòng gọi 1-1, bạn nhấn vào biểu tượng lá chắn trên thanh công cụ để gửi báo cáo. Hệ thống sẽ ghi nhận tự động mà không ngắt kết nối; nếu bạn chọn chặn người dùng, hệ thống sẽ lập tức chuyển sang đối tác mới."
        },
        {
            "cat": "An toàn & Báo cáo",
            "q": "Quy trình khiếu nại và xem xét mở khóa tài khoản mất bao lâu?",
            "a": "Mọi yêu cầu khiếu nại và báo cáo vi phạm được đội ngũ kiểm duyệt LEATAL tiếp nhận và phản hồi kết quả trong vòng 24 giờ làm việc. Bạn có thể theo dõi trực tiếp tại mục Báo cáo vi phạm hoặc Hỗ trợ & Khiếu nại."
        },
        {
            "cat": "Lỗi kỹ thuật",
            "q": "Cách khắc phục lỗi không nhận Micro hoặc Camera trên trình duyệt",
            "a": "Hãy nhấn vào biểu tượng ổ khóa bên trái thanh địa chỉ trình duyệt (Chrome/Edge/Safari), chọn Cài đặt trang web và chuyển quyền Micro cùng Máy ảnh sang Cho phép (Allow), sau đó tải lại trang."
        },
        {
            "cat": "Luyện nói 1-1",
            "q": "Cách hoạt động của tính năng ghép cặp trình độ A1 - C2 trên LEATAL",
            "a": "Hệ thống ghép đôi ưu tiên kết nối những người học có cùng hoặc chênh lệch tối đa 1 bậc trình độ CEFR (A1 đến C2) và trùng chủ đề luyện tập đã chọn tại Sảnh tìm bạn học."
        },
        {
            "cat": "Tài khoản & Bảo mật",
            "q": "Làm thế nào để đổi mật khẩu hoặc đăng xuất khỏi thiết bị lạ?",
            "a": "Bạn vào mục Cài đặt & Riêng tư → chọn tab Bảo mật & Xác minh OTP để đổi mật khẩu định kỳ hoặc bấm Đăng xuất khỏi tất cả thiết bị khác."
        },
    ]

    return render_template(
        "safety/index.html",
        current_user=user,
        section=section,
        status_filter=status_filter,
        q=q,
        reports=filtered_reports,
        count_rp_all=count_rp_all,
        count_rp_review=count_rp_review,
        count_rp_done=count_rp_done,
        tickets=all_tickets,
        count_sp_replied=count_sp_replied,
        blocked_users=blocked_users,
        recent_partners=recent_partners,
        faq_items=faq_items
    )
import os
import re
import io
import base64
import hashlib
import random
import secrets
from urllib.parse import urlencode
from datetime import datetime, timedelta
from functools import wraps
import requests
from dotenv import load_dotenv
from PIL import Image
from flask import Blueprint, render_template, request, redirect, url_for, flash, session, current_app, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from core.database import get_db
from core.mailer import send_otp_email
from core.home_content_service import ensure_home_content_schema, get_approved_home_bundle
from core.weekly_challenge_service import get_user_challenge_view, perform_challenge_action

def _get_safe_home_bundle(uid=None):
    _c = get_db()
    try:
        ensure_home_content_schema(_c)
        bundle = get_approved_home_bundle(_c)
        ch_view = get_user_challenge_view(_c, uid)
        bundle["challenge"] = ch_view["challenge"]
        bundle["challenge_state"] = ch_view["state"]
        return bundle
    finally:
        _c.close()

load_dotenv()

account_bp = Blueprint("account", __name__, url_prefix="/auth")
profile_bp = Blueprint("profile", __name__, url_prefix="/account")

BANNED_WORDS = ["admin", "leatal", "zalo", "facebook", "http", "www", "@"]


def calc_age(dob_str):
    dob = datetime.strptime(dob_str, "%Y-%m-%d").date()
    today = datetime.today().date()
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


def is_profile_complete(user):
    return all([user["ten_hien_thi"], user["gioi_tinh"], user["ngay_sinh"], user["ma_trinh_do"], user["ma_muc_tieu"]])


def image_file_to_data_url(file_storage, max_size=(400, 400), quality=82):
    """Đọc ảnh upload, resize + nén JPEG rồi trả về chuỗi Base64 Data URL."""
    img = Image.open(file_storage.stream)
    if img.mode in ("RGBA", "P"):
        img = img.convert("RGB")
    img.thumbnail(max_size)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality, optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
    return f"data:image/jpeg;base64,{b64}"


def is_blocked_between(conn, user_a, user_b):
    if not user_a or not user_b or int(user_a) == int(user_b):
        return False
    try:
        row = conn.execute(
            """
            SELECT 1 FROM chan
            WHERE ((ma_nguoi_chan = ? AND ma_nguoi_bi_chan = ?)
                OR (ma_nguoi_chan = ? AND ma_nguoi_bi_chan = ?))
              AND ngay_bo_chan IS NULL
            LIMIT 1
            """,
            (user_a, user_b, user_b, user_a),
        ).fetchone()
        return bool(row)
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        return False


def push_profile_viewed_notification(conn, viewer_id, target_user_id):
    if not viewer_id or not target_user_id or int(viewer_id) == int(target_user_id):
        return
    if is_blocked_between(conn, viewer_id, target_user_id):
        return

    now_dt = datetime.now()
    now_str = now_dt.strftime("%Y-%m-%d %H:%M:%S")
    minute_prefix = now_dt.strftime("%Y-%m-%d %H:%M:00")

    try:
        viewer = conn.execute(
            "SELECT ten_hien_thi, username FROM nguoi_dung WHERE ma_nguoi_dung = ?",
            (viewer_id,),
        ).fetchone()
        viewer_name = (
            (viewer["ten_hien_thi"] or viewer["username"] or "Một người học")
            if viewer
            else "Một người học"
        )

        recent = conn.execute(
            """
            SELECT 1 FROM thong_bao
            WHERE ma_nguoi_nhan = ?
              AND loai_thong_bao = 'info'
              AND ma_doi_tuong = ?
              AND ngay_tao >= ?
            LIMIT 1
            """,
            (target_user_id, viewer_id, minute_prefix),
        ).fetchone()
        if recent:
            return

        conn.execute(
            """
            INSERT INTO thong_bao (
                ma_nguoi_nhan, loai_thong_bao, tieu_de, noi_dung,
                lien_ket, ma_doi_tuong, da_doc, ngay_tao
            )
            VALUES (?, 'info', ?, ?, ?, ?, 0, ?)
            """,
            (
                target_user_id,
                f"{viewer_name} đã xem hồ sơ của bạn",
                f"{viewer_name} vừa ghé thăm trang hồ sơ cá nhân của bạn trên LEATAL.",
                url_for("profile.view", user_id=viewer_id),
                viewer_id,
                now_str,
            ),
        )
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        uid = session.get("user_id")
        if not uid:
            return redirect(url_for("account.login"))
        conn = get_db()
        user = conn.execute("SELECT * FROM nguoi_dung WHERE ma_nguoi_dung = ?", (uid,)).fetchone()
        conn.close()
        if not user:
            session.clear()
            return redirect(url_for("account.login"))
        if user["trang_thai_tai_khoan"] == "Chờ xóa":
            return redirect(url_for("profile.restore_account"))
        return f(*args, **kwargs)
    return decorated


# ================= ĐĂNG KÝ / ĐĂNG NHẬP / ĐĂNG XUẤT / QUÊN MẬT KHẨU =================

@account_bp.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        email_raw = request.form.get("email", "").strip()
        email_norm = email_raw.lower()
        ngay_sinh = request.form.get("ngay_sinh", "").strip()
        mat_khau = request.form.get("mat_khau", "")
        dong_y = request.form.get("dong_y")

        if not dong_y:
            flash("Bạn cần đồng ý với Điều khoản sử dụng và Chính sách quyền riêng tư.", "danger")
            return render_template("account/register.html")

        try:
            if calc_age(ngay_sinh) < 18:
                flash("Người đăng ký phải từ đủ 18 tuổi trở lên.", "danger")
                return render_template("account/register.html")
        except ValueError:
            flash("Ngày sinh không hợp lệ.", "danger")
            return render_template("account/register.html")

        conn = get_db()
        if conn.execute("SELECT 1 FROM nguoi_dung WHERE email_chuan_hoa = ?", (email_norm,)).fetchone():
            conn.close()
            flash("Email này đã được đăng ký. Vui lòng đăng nhập.", "danger")
            return redirect(url_for("account.login"))

        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        uname = re.sub(r"[^a-z0-9]", "", email_norm.split("@")[0])[:16] + str(random.randint(10, 99))
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO nguoi_dung (email, email_chuan_hoa, username, mat_khau_da_bam, ngay_sinh, trang_thai_tai_khoan, ngay_tao)
            VALUES (?, ?, ?, ?, ?, 'Chờ xác minh', ?)
        """, (email_raw, email_norm, uname, generate_password_hash(mat_khau), ngay_sinh, datetime.now().strftime("%m/%Y")))
        uid = cur.lastrowid

        otp = f"{random.randint(100000, 999999)}"
        cur.execute("""
            INSERT INTO ma_xac_thuc (ma_nguoi_dung, loai_xac_thuc, ma_bam, het_han, ngay_tao)
            VALUES (?, 'Xác minh email', ?, ?, ?)
        """, (uid, hashlib.sha256(otp.encode()).hexdigest(), (datetime.now() + timedelta(minutes=15)).strftime("%Y-%m-%d %H:%M:%S"), now))
        cur.execute("INSERT INTO cai_dat_rieng_tu (ma_nguoi_dung) VALUES (?)", (uid,))
        cur.execute("INSERT INTO phien_dang_nhap (ma_nguoi_dung, thiet_bi, dia_chi, dang_hoat_dong, thoi_diem) VALUES (?, 'Trình duyệt Web hiện tại', 'Việt Nam', 1, 'Đang hoạt động')", (uid,))
        conn.commit()
        conn.close()

        session["user_id"] = uid
        sent_ok, err_msg = send_otp_email(email_raw, otp, "xác minh tài khoản")
        if sent_ok:
            session.pop("demo_otp", None)
            flash(f"Đã gửi mã xác minh 6 số tới hộp thư {email_raw}. Vui lòng kiểm tra email (kể cả mục Spam).", "success")
        else:
            session["demo_otp"] = otp
            flash(f"Chưa gửi được email ({err_msg}). Mã OTP dự phòng: {otp}", "info")
        return redirect(url_for("profile.security"))

    return render_template("account/register.html")


@account_bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email_norm = request.form.get("email", "").strip().lower()
        mat_khau = request.form.get("mat_khau", "")

        conn = get_db()
        user = conn.execute("SELECT * FROM nguoi_dung WHERE email_chuan_hoa = ?", (email_norm,)).fetchone()
        conn.close()

        if not user or not user["mat_khau_da_bam"] or not check_password_hash(user["mat_khau_da_bam"], mat_khau):
            flash("Email hoặc mật khẩu không chính xác.", "danger")
            return render_template("account/login.html")

        if user["trang_thai_tai_khoan"] == "Đã ẩn danh":
            flash("Tài khoản đã bị xóa vĩnh viễn.", "danger")
            return render_template("account/login.html")

        session["user_id"] = user["ma_nguoi_dung"]
        if user["trang_thai_tai_khoan"] == "Chờ xóa":
            return redirect(url_for("profile.restore_account"))
        if user["trang_thai_tai_khoan"] == "Chờ xác minh":
            return redirect(url_for("profile.security"))

        return redirect(url_for("profile.home"))

    return render_template("account/login.html")


@account_bp.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("account.login"))


@account_bp.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if request.method == "POST":
        email_raw = (request.form.get("email") or "").strip()
        email_norm = email_raw.lower()

        if not email_norm:
            flash("Vui lòng nhập địa chỉ email đã đăng ký.", "danger")
            return render_template("account/forgot_password.html", email=email_raw)

        conn = get_db()
        user = conn.execute(
            "SELECT ma_nguoi_dung, email FROM nguoi_dung WHERE email_chuan_hoa = ? AND trang_thai_tai_khoan = 'Hoạt động'",
            (email_norm,)
        ).fetchone()

        if not user:
            conn.close()
            flash("Không tìm thấy tài khoản hoạt động gắn với email này.", "danger")
            return render_template("account/forgot_password.html", email=email_raw)

        otp_code = f"{random.randint(100000, 999999)}"
        now_dt = datetime.now()
        now_str = now_dt.strftime("%Y-%m-%d %H:%M:%S")
        exp_str = (now_dt + timedelta(minutes=10)).strftime("%Y-%m-%d %H:%M:%S")

        conn.execute("""
            UPDATE ma_xac_thuc
            SET thoi_diem_dung = ?
            WHERE ma_nguoi_dung = ? AND loai_xac_thuc = 'QUEN_MAT_KHAU' AND thoi_diem_dung IS NULL
        """, (now_str, user["ma_nguoi_dung"]))

        conn.execute("""
            INSERT INTO ma_xac_thuc (ma_nguoi_dung, loai_xac_thuc, ma_bam, het_han, so_lan_sai, ngay_tao)
            VALUES (?, 'QUEN_MAT_KHAU', ?, ?, 0, ?)
        """, (user["ma_nguoi_dung"], generate_password_hash(otp_code), exp_str, now_str))

        conn.commit()
        conn.close()

        session["reset_email"] = email_norm
        sent_ok, err_msg = send_otp_email(email_raw, otp_code, "khôi phục mật khẩu")
        if sent_ok:
            flash(f"Mã xác thực OTP 6 số đã được gửi tới email {email_raw}. Vui lòng kiểm tra hộp thư.", "success")
        else:
            flash(f"Lỗi gửi email ({err_msg}). Mã OTP dự phòng: {otp_code}", "info")
        return redirect(url_for("account.reset_password"))

    return render_template("account/forgot_password.html", email="")


@account_bp.route("/reset-password", methods=["GET", "POST"])
def reset_password():
    email_norm = session.get("reset_email")
    if not email_norm:
        flash("Vui lòng nhập email để nhận mã khôi phục mật khẩu.", "danger")
        return redirect(url_for("account.forgot_password"))

    if request.method == "POST":
        otp_input = (request.form.get("otp") or "").strip()
        new_pw = request.form.get("new_password") or ""
        confirm_pw = request.form.get("confirm_password") or ""

        if len(new_pw) < 8:
            flash("Mật khẩu mới phải có ít nhất 8 ký tự.", "danger")
            return render_template("account/reset_password.html", email=email_norm)

        if new_pw != confirm_pw:
            flash("Mật khẩu xác nhận không khớp.", "danger")
            return render_template("account/reset_password.html", email=email_norm)

        conn = get_db()
        user = conn.execute(
            "SELECT ma_nguoi_dung FROM nguoi_dung WHERE email_chuan_hoa = ?",
            (email_norm,)
        ).fetchone()

        if not user:
            conn.close()
            return redirect(url_for("account.forgot_password"))

        token_row = conn.execute("""
            SELECT * FROM ma_xac_thuc
            WHERE ma_nguoi_dung = ? AND loai_xac_thuc = 'QUEN_MAT_KHAU' AND thoi_diem_dung IS NULL
            ORDER BY ma_xac_thuc DESC LIMIT 1
        """, (user["ma_nguoi_dung"],)).fetchone()

        if not token_row:
            conn.close()
            flash("Mã xác thực không tồn tại hoặc đã được sử dụng. Vui lòng yêu cầu mã mới.", "danger")
            return redirect(url_for("account.forgot_password"))

        now_dt = datetime.now()
        now_str = now_dt.strftime("%Y-%m-%d %H:%M:%S")
        exp_dt = datetime.strptime(token_row["het_han"], "%Y-%m-%d %H:%M:%S")

        if now_dt > exp_dt:
            conn.close()
            flash("Mã OTP đã hết hạn (quá 10 phút). Vui lòng gửi lại yêu cầu mới.", "danger")
            return redirect(url_for("account.forgot_password"))

        if token_row["so_lan_sai"] >= 5:
            conn.close()
            flash("Bạn đã nhập sai mã OTP quá 5 lần. Vui lòng lấy mã mới.", "danger")
            return redirect(url_for("account.forgot_password"))

        if not check_password_hash(token_row["ma_bam"], otp_input):
            new_fails = token_row["so_lan_sai"] + 1
            conn.execute(
                "UPDATE ma_xac_thuc SET so_lan_sai = ? WHERE ma_xac_thuc = ?",
                (new_fails, token_row["ma_xac_thuc"])
            )
            conn.commit()
            conn.close()
            flash(f"Mã OTP không chính xác (còn {5 - new_fails} lần thử).", "danger")
            return render_template("account/reset_password.html", email=email_norm)

        conn.execute(
            "UPDATE nguoi_dung SET mat_khau_da_bam = ? WHERE ma_nguoi_dung = ?",
            (generate_password_hash(new_pw), user["ma_nguoi_dung"])
        )
        conn.execute(
            "UPDATE ma_xac_thuc SET thoi_diem_dung = ? WHERE ma_xac_thuc = ?",
            (now_str, token_row["ma_xac_thuc"])
        )
        conn.execute(
            "UPDATE phien_dang_nhap SET dang_hoat_dong = 0 WHERE ma_nguoi_dung = ?",
            (user["ma_nguoi_dung"],)
        )
        conn.commit()
        conn.close()

        session.pop("reset_email", None)
        flash("Đặt lại mật khẩu thành công! Vui lòng đăng nhập bằng mật khẩu mới.", "success")
        return redirect(url_for("account.login"))

    return render_template("account/reset_password.html", email=email_norm)


@account_bp.route("/google-login")
def google_login():
    client_id = (os.getenv("GOOGLE_CLIENT_ID") or "").strip()
    if not client_id or "your-google-client-id" in client_id:
        flash("Chưa cấu hình GOOGLE_CLIENT_ID trong file .env.", "danger")
        return redirect(url_for("account.login"))

    state_token = secrets.token_urlsafe(24)
    session["google_oauth_state"] = state_token
    redirect_uri = url_for("account.google_callback", _external=True)

    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state_token,
        "prompt": "select_account"
    }
    return redirect(f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}")


@account_bp.route("/google/callback")
def google_callback():
    state_param = request.args.get("state", "")
    code = request.args.get("code", "")
    if not code or state_param != session.pop("google_oauth_state", None):
        flash("Phiên xác thực Google không hợp lệ hoặc đã bị hủy.", "danger")
        return redirect(url_for("account.login"))

    client_id = (os.getenv("GOOGLE_CLIENT_ID") or "").strip()
    client_secret = (os.getenv("GOOGLE_CLIENT_SECRET") or "").strip()
    redirect_uri = url_for("account.google_callback", _external=True)

    try:
        token_res = requests.post(
            "https://oauth2.googleapis.com/token",
            data={
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code"
            },
            timeout=12
        ).json()

        access_token = token_res.get("access_token")
        if not access_token:
            flash("Không lấy được mã truy cập từ Google OAuth2.", "danger")
            return redirect(url_for("account.login"))

        userinfo = requests.get(
            "https://www.googleapis.com/oauth2/v3/userinfo",
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=12
        ).json()
    except Exception as exc:
        flash(f"Lỗi kết nối tới máy chủ Google: {exc}", "danger")
        return redirect(url_for("account.login"))

    email_raw = (userinfo.get("email") or "").strip()
    email_norm = email_raw.lower()
    full_name = (userinfo.get("name") or email_norm.split("@")[0]).strip()[:30]

    if not email_norm:
        flash("Tài khoản Google không cung cấp địa chỉ email.", "danger")
        return redirect(url_for("account.login"))

    conn = get_db()
    user = conn.execute("SELECT * FROM nguoi_dung WHERE email_chuan_hoa = ?", (email_norm,)).fetchone()

    if user:
        if user["trang_thai_tai_khoan"] == "Đã ẩn danh":
            conn.close()
            flash("Tài khoản này đã bị xóa vĩnh viễn.", "danger")
            return redirect(url_for("account.login"))
        uid = user["ma_nguoi_dung"]
        if user["trang_thai_tai_khoan"] == "Chờ xác minh":
            conn.execute("UPDATE nguoi_dung SET trang_thai_tai_khoan = 'Hoạt động' WHERE ma_nguoi_dung = ?", (uid,))
            conn.commit()
    else:
        uname = re.sub(r"[^a-z0-9]", "", email_norm.split("@")[0])[:16] + str(random.randint(10, 99))
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO nguoi_dung (email, email_chuan_hoa, username, ten_hien_thi, trang_thai_tai_khoan, ngay_tao)
            VALUES (?, ?, ?, ?, 'Hoạt động', ?)
        """, (email_raw, email_norm, uname, full_name, datetime.now().strftime("%m/%Y")))
        uid = cur.lastrowid
        cur.execute("INSERT INTO cai_dat_rieng_tu (ma_nguoi_dung) VALUES (?)", (uid,))
        cur.execute("""
            INSERT INTO phien_dang_nhap (ma_nguoi_dung, thiet_bi, dia_chi, dang_hoat_dong, thoi_diem)
            VALUES (?, 'Google OAuth2 (Web)', 'Việt Nam', 1, 'Đang hoạt động')
        """, (uid,))
        conn.commit()

    conn.close()
    session["user_id"] = uid
    flash(f"Đăng nhập Google thành công ({email_raw})!", "success")
    return redirect(url_for("profile.home"))


@profile_bp.route("/home")
@login_required
def home():
    uid = session["user_id"]
    conn = get_db()
    q = conn.execute
    u = q("SELECT * FROM nguoi_dung WHERE ma_nguoi_dung=?", (uid,)).fetchone()
    lv = q("SELECT ten_trinh_do FROM trinh_do WHERE ma_trinh_do=?", (u["ma_trinh_do"],)).fetchone()
    gl = q("SELECT ten_muc_tieu FROM muc_tieu WHERE ma_muc_tieu=?", (u["ma_muc_tieu"],)).fetchone()
    calls = q("SELECT COUNT(*) FROM tham_gia WHERE ma_nguoi_dung=?", (uid,)).fetchone()[0]
    friends = q("SELECT COUNT(*) FROM ban_be WHERE (ma_nguoi_dung_a=? OR ma_nguoi_dung_b=?) AND trang_thai='Đang hoạt động'", (uid, uid)).fetchone()[0]
    rows = q("SELECT p.thoi_diem_bat_dau FROM tham_gia t JOIN phien_luyen_tap p ON t.ma_phien=p.ma_phien WHERE t.ma_nguoi_dung=?", (uid,)).fetchall()
    conn.close()
    days = set()
    for r in rows:
        try:
            days.add(datetime.fromisoformat(str(r[0] or "")[:10]).date())
        except ValueError:
            pass
    d = datetime.today().date()
    d = d if d in days else d - timedelta(days=1)
    st = 0
    while d in days:
        st += 1
        d -= timedelta(days=1)
    fb = "Not set" if u["ngon_ngu_giao_dien"] == "en" else "Chưa cập nhật"
    return render_template("account/home.html", user=u, level_name=lv[0] if lv else fb, goal_name=gl[0] if gl else fb, total_calls=calls, total_friends=friends, streak_days=st, profile_ready=is_profile_complete(u), daily=_get_safe_home_bundle(uid))


@profile_bp.route("/home/challenge", methods=["POST"])
@login_required
def home_challenge_toggle():
    uid = session["user_id"]
    payload = request.get_json(silent=True) or request.form or {}
    action = (payload.get("action") or "join").strip()
    if action not in ("join", "leave", "next"):
        action = "join"
    try:
        ma_tham_gia = int(payload.get("ma_tham_gia") or 0)
    except (TypeError, ValueError):
        ma_tham_gia = 0
    try:
        ma_noi_dung = int(payload.get("ma_noi_dung") or 0)
    except (TypeError, ValueError):
        ma_noi_dung = 0

    conn = get_db()
    try:
        state = perform_challenge_action(conn, uid, ma_tham_gia=ma_tham_gia, ma_noi_dung=ma_noi_dung, action=action)
    finally:
        conn.close()

    if not state:
        return jsonify({"ok": False, "error": "Chưa có thử thách tuần nào đang hoạt động."}), 404
    return jsonify({"ok": True, "state": state})


# ================= 1. HỒ SƠ CÁ NHÂN (ẢNH 1: TK-02) =================

@profile_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile_view():
    uid = session["user_id"]
    conn = get_db()
    user = conn.execute("SELECT * FROM nguoi_dung WHERE ma_nguoi_dung = ?", (uid,)).fetchone()

    if request.method == "POST":
        action = request.form.get("action", "update_profile")

        if action == "update_cover":
            file = request.files.get("anh_bia")
            if file and file.filename:
                ext = os.path.splitext(file.filename)[1].lower()
                if ext in (".jpg", ".jpeg", ".png", ".webp"):
                    try:
                        cover_url = image_file_to_data_url(file, max_size=(1200, 400), quality=80)
                        conn.execute("UPDATE nguoi_dung SET anh_bia = ? WHERE ma_nguoi_dung = ?", (cover_url, uid))
                        conn.commit()
                        flash("Đã cập nhật ảnh bìa hồ sơ!", "success")
                    except Exception:
                        flash("Không thể xử lý file ảnh bìa. Vui lòng chọn ảnh khác.", "danger")
            conn.close()
            return redirect(url_for("profile.profile_view"))

        elif action == "update_avatar":
            file = request.files.get("anh_dai_dien")
            if file and file.filename:
                ext = os.path.splitext(file.filename)[1].lower()
                if ext not in (".jpg", ".jpeg", ".png", ".webp"):
                    flash("Ảnh đại diện chỉ hỗ trợ JPG, PNG hoặc WebP.", "danger")
                else:
                    file.seek(0, os.SEEK_END)
                    if file.tell() > 5 * 1024 * 1024:
                        flash("Dung lượng ảnh đại diện tối đa 5MB.", "danger")
                    else:
                        file.seek(0)
                        try:
                            avatar_url = image_file_to_data_url(file, max_size=(400, 400), quality=82)
                            conn.execute("UPDATE nguoi_dung SET anh_dai_dien = ? WHERE ma_nguoi_dung = ?", (avatar_url, uid))
                            conn.commit()
                            flash("Đã cập nhật ảnh đại diện!", "success")
                        except Exception:
                            flash("Không thể xử lý ảnh đại diện. Vui lòng chọn ảnh khác.", "danger")
            conn.close()
            return redirect(url_for("profile.profile_view"))

        ten_hien_thi = request.form.get("ten_hien_thi", "").strip()
        username = request.form.get("username", "").strip().lstrip("@")
        so_dien_thoai = request.form.get("so_dien_thoai", "").strip()
        gioi_tinh = request.form.get("gioi_tinh", "").strip()
        ma_trinh_do = request.form.get("ma_trinh_do", "").strip()
        ma_trinh_do_muc_tieu = request.form.get("ma_trinh_do_muc_tieu", "").strip()
        ma_muc_tieu = request.form.get("ma_muc_tieu", "").strip()
        gioi_thieu = request.form.get("gioi_thieu", "").strip()
        selected_topics = request.form.getlist("chu_de")

        if not ten_hien_thi or len(ten_hien_thi) > 30 or any(w in ten_hien_thi.lower() for w in BANNED_WORDS):
            flash("Họ tên hiển thị không hợp lệ hoặc chứa từ khóa bị cấm.", "danger")
        elif len(gioi_thieu) > 300:
            flash("Giới thiệu bản thân tối đa 300 ký tự.", "danger")
        else:
            avatar_path = user["anh_dai_dien"]
            file = request.files.get("anh_dai_dien")
            if file and file.filename:
                ext = os.path.splitext(file.filename)[1].lower()
                if ext not in (".jpg", ".jpeg", ".png", ".webp"):
                    flash("Ảnh đại diện chỉ hỗ trợ JPG, PNG hoặc WebP.", "danger")
                    conn.close()
                    return redirect(url_for("profile.profile_view"))
                file.seek(0, os.SEEK_END)
                if file.tell() > 5 * 1024 * 1024:
                    flash("Dung lượng ảnh đại diện tối đa 5MB.", "danger")
                    conn.close()
                    return redirect(url_for("profile.profile_view"))
                file.seek(0)
                try:
                    avatar_path = image_file_to_data_url(file, max_size=(400, 400), quality=82)
                except Exception:
                    flash("Không thể xử lý ảnh đại diện. Vui lòng chọn ảnh khác.", "danger")
                    conn.close()
                    return redirect(url_for("profile.profile_view"))

            conn.execute("""
                UPDATE nguoi_dung
                SET ten_hien_thi = ?, username = ?, so_dien_thoai = ?, gioi_tinh = ?,
                    ma_trinh_do = ?, ma_trinh_do_muc_tieu = ?, ma_muc_tieu = ?,
                    gioi_thieu = ?, anh_dai_dien = ?
                WHERE ma_nguoi_dung = ?
            """, (
                ten_hien_thi, username or user["username"], so_dien_thoai or None, gioi_tinh,
                ma_trinh_do, ma_trinh_do_muc_tieu or None, ma_muc_tieu,
                gioi_thieu or None, avatar_path, uid
            ))

            conn.execute("DELETE FROM quan_tam WHERE ma_nguoi_dung = ?", (uid,))
            for idx, tid in enumerate(selected_topics, start=1):
                conn.execute("INSERT INTO quan_tam VALUES (?, ?, ?)", (uid, tid, idx))

            conn.commit()
            flash("Đã cập nhật thông tin hồ sơ cá nhân!", "success")

        conn.close()
        return redirect(url_for("profile.profile_view"))

    levels = conn.execute("SELECT * FROM trinh_do WHERE trang_thai = 'Hiện' ORDER BY thu_tu").fetchall()
    goals = conn.execute("SELECT * FROM muc_tieu WHERE trang_thai = 'Hiện'").fetchall()
    topics = conn.execute("SELECT * FROM chu_de WHERE trang_thai = 'Hiện'").fetchall()
    user_topics = conn.execute("""
        SELECT cd.* FROM quan_tam qt JOIN chu_de cd ON qt.ma_chu_de = cd.ma_chu_de
        WHERE qt.ma_nguoi_dung = ? ORDER BY qt.muc_do_uu_tien
    """, (uid,)).fetchall()
    user_topic_ids = [t["ma_chu_de"] for t in user_topics]

    level_row = conn.execute("SELECT * FROM trinh_do WHERE ma_trinh_do = ?", (user["ma_trinh_do"],)).fetchone()
    goal_row = conn.execute("SELECT * FROM muc_tieu WHERE ma_muc_tieu = ?", (user["ma_muc_tieu"],)).fetchone()

    total_calls = conn.execute("SELECT COUNT(*) FROM tham_gia WHERE ma_nguoi_dung = ?", (uid,)).fetchone()[0]
    total_friends = conn.execute("SELECT COUNT(*) FROM ban_be WHERE (ma_nguoi_dung_a = ? OR ma_nguoi_dung_b = ?) AND trang_thai = 'Đang hoạt động'", (uid, uid)).fetchone()[0]

    dob_display = ""
    if user["ngay_sinh"]:
        try:
            dob_display = datetime.strptime(user["ngay_sinh"], "%Y-%m-%d").strftime("%d/%m/%Y")
        except ValueError:
            dob_display = user["ngay_sinh"]

    conn.close()
    return render_template(
        "account/profile.html",
        user=user,
        levels=levels,
        goals=goals,
        topics=topics,
        user_topics=user_topics,
        user_topic_ids=user_topic_ids,
        level_name=level_row["ten_trinh_do"] if level_row else "Chưa cập nhật",
        goal_name=goal_row["ten_muc_tieu"] if goal_row else "Chưa cập nhật",
        dob_display=dob_display,
        total_calls=total_calls,
        total_friends=total_friends,
        profile_ready=is_profile_complete(user),
        is_readonly=False,
        is_friend=False,
        is_restricted=False,
    )


# ================= 2. CÀI ĐẶT TÀI KHOẢN & QUYỀN RIÊNG TƯ (ẢNH 2: TK-04 & TK-05) =================

@profile_bp.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    uid = session["user_id"]
    conn = get_db()
    user = conn.execute("SELECT * FROM nguoi_dung WHERE ma_nguoi_dung = ?", (uid,)).fetchone()
    privacy = conn.execute("SELECT * FROM cai_dat_rieng_tu WHERE ma_nguoi_dung = ?", (uid,)).fetchone()

    if request.method == "POST":
        action = request.form.get("action", "save_settings")

        if action == "save_settings":
            show_avatar_bio = 1 if request.form.get("cong_khai_avatar_bio") else 0
            lang_ui = request.form.get("ngon_ngu_giao_dien", "vi")

            conn.execute("""
                UPDATE cai_dat_rieng_tu
                SET hien_trang_thai_truc_tuyen = ?, hien_nhom_tuoi = ?,
                    hien_anh_dai_dien = ?, hien_gioi_thieu = ?, hien_quoc_gia = ?,
                    tb_cuoc_goi_ban_be = ?, tb_tin_nhan_moi = ?,
                    tb_ket_qua_bao_cao = ?, tb_goi_y_ban_hoc = ?
                WHERE ma_nguoi_dung = ?
            """, (
                1 if request.form.get("hien_trang_thai_truc_tuyen") else 0,
                1 if request.form.get("hien_nhom_tuoi") else 0,
                show_avatar_bio, show_avatar_bio,
                1 if request.form.get("hien_quoc_gia") else 0,
                1 if request.form.get("tb_cuoc_goi_ban_be") else 0,
                1 if request.form.get("tb_tin_nhan_moi") else 0,
                1 if request.form.get("tb_ket_qua_bao_cao") else 0,
                1 if request.form.get("tb_goi_y_ban_hoc") else 0,
                uid
            ))
            conn.execute("UPDATE nguoi_dung SET ngon_ngu_giao_dien = ? WHERE ma_nguoi_dung = ?", (lang_ui, uid))
            conn.commit()
            flash("Đã lưu cài đặt tài khoản & quyền riêng tư!", "success")

        elif action == "delete_account":
            pw_del = request.form.get("pw_for_delete", "")
            if not user["mat_khau_da_bam"] or not check_password_hash(user["mat_khau_da_bam"], pw_del):
                flash("Mật khẩu xác nhận không chính xác.", "danger")
            else:
                now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                conn.execute("UPDATE nguoi_dung SET trang_thai_tai_khoan = 'Chờ xóa', ngay_yeu_cau_xoa = ? WHERE ma_nguoi_dung = ?", (now, uid))
                conn.commit()
                conn.close()
                return redirect(url_for("profile.restore_account"))

        conn.close()
        return redirect(url_for("profile.settings"))

    conn.close()
    return render_template("account/settings.html", user=user, privacy=privacy, profile_ready=is_profile_complete(user))


@profile_bp.route("/restore", methods=["GET", "POST"])
def restore_account():
    uid = session.get("user_id")
    if not uid:
        return redirect(url_for("account.login"))
    conn = get_db()
    user = conn.execute("SELECT * FROM nguoi_dung WHERE ma_nguoi_dung = ?", (uid,)).fetchone()
    if not user or user["trang_thai_tai_khoan"] != "Chờ xóa":
        conn.close()
        return redirect(url_for("profile.profile_view"))

    req_time = datetime.strptime(user["ngay_yeu_cau_xoa"], "%Y-%m-%d %H:%M:%S")
    deadline = req_time + timedelta(days=90)
    days_left = max(0, (deadline - datetime.now()).days)

    if request.method == "POST":
        if days_left > 0:
            conn.execute("UPDATE nguoi_dung SET trang_thai_tai_khoan = 'Hoạt động', ngay_yeu_cau_xoa = NULL WHERE ma_nguoi_dung = ?", (uid,))
            conn.commit()
            conn.close()
            flash("Đã hủy yêu cầu xóa và khôi phục tài khoản thành công!", "success")
            return redirect(url_for("profile.profile_view"))
        flash("Đã quá hạn 90 ngày khôi phục.", "danger")

    conn.close()
    return render_template("account/restore_account.html", user=user, deadline=deadline.strftime("%d/%m/%Y"), days_left=days_left)


# ================= 3. LỊCH SỬ LUYỆN TẬP (ẢNH 3: TK-06-01) =================

@profile_bp.route("/history")
@login_required
def history():
    uid = session["user_id"]
    tab_type = request.args.get("type", "all")
    topic_filter = request.args.get("topic", "all")
    q = request.args.get("q", "").strip().lower()
    page = max(1, int(request.args.get("page", 1)))
    per_page = 5

    conn = get_db()
    user = conn.execute("SELECT * FROM nguoi_dung WHERE ma_nguoi_dung = ?", (uid,)).fetchone()
    topics = conn.execute("SELECT * FROM chu_de WHERE trang_thai = 'Hiện'").fetchall()

    rows = conn.execute("""
        SELECT p.*, cd.ten_tieng_anh AS topic_en, cd.ma_chu_de,
               u2.ma_nguoi_dung AS partner_id, u2.ten_hien_thi AS partner_name,
               u2.ma_trinh_do AS partner_level, u2.ma_quoc_gia AS partner_country
        FROM phien_luyen_tap p
        JOIN tham_gia tg1 ON p.ma_phien = tg1.ma_phien AND tg1.ma_nguoi_dung = ?
        LEFT JOIN tham_gia tg2 ON p.ma_phien = tg2.ma_phien AND tg2.ma_nguoi_dung != ?
        LEFT JOIN nguoi_dung u2 ON tg2.ma_nguoi_dung = u2.ma_nguoi_dung
        LEFT JOIN chu_de cd ON p.ma_chu_de = cd.ma_chu_de
        ORDER BY p.thoi_diem_bat_dau DESC
    """, (uid, uid)).fetchall()

    friend_rows = conn.execute("""
        SELECT CASE WHEN ma_nguoi_dung_a = ? THEN ma_nguoi_dung_b ELSE ma_nguoi_dung_a END AS fid
        FROM ban_be WHERE (ma_nguoi_dung_a = ? OR ma_nguoi_dung_b = ?) AND trang_thai = 'Đang hoạt động'
    """, (uid, uid, uid)).fetchall()
    friend_ids = {r["fid"] for r in friend_rows}
    conn.close()

    all_items = []
    total_seconds = 0
    unique_partners = set()

    for r in rows:
        mins, secs = 0, 0
        can_report = False
        if r["thoi_diem_ket_noi"] and r["thoi_diem_ket_thuc"]:
            t1 = datetime.strptime(r["thoi_diem_ket_noi"], "%Y-%m-%d %H:%M:%S")
            t2 = datetime.strptime(r["thoi_diem_ket_thuc"], "%Y-%m-%d %H:%M:%S")
            diff = max(0, int((t2 - t1).total_seconds()))
            total_seconds += diff
            mins, secs = divmod(diff, 60)
            can_report = (datetime.now() - t2).total_seconds() <= 72 * 3600

        if r["partner_id"]:
            unique_partners.add(r["partner_id"])

        dt_obj = datetime.strptime(r["thoi_diem_bat_dau"], "%Y-%m-%d %H:%M:%S")
        if dt_obj.date() == datetime.today().date():
            time_label = f"Hôm nay, {dt_obj.strftime('%H:%M')}"
        elif dt_obj.date() == (datetime.today() - timedelta(days=1)).date():
            time_label = f"Hôm qua, {dt_obj.strftime('%H:%M')}"
        else:
            time_label = dt_obj.strftime("%d/%m/%Y, %H:%M")

        all_items.append({
            "ma_phien": r["ma_phien"],
            "loai_phien": r["loai_phien"],
            "loai_label": "Ghép ngẫu nhiên" if r["loai_phien"] == "Ghép cặp" else "Gọi bạn bè",
            "ma_chu_de": r["ma_chu_de"],
            "topic_tag": f"#{r['topic_en']}" if r["topic_en"] else "#FreeTalk",
            "time_label": time_label,
            "duration_label": f"{mins:02d} phút {secs:02d} giây",
            "partner_id": r["partner_id"],
            "partner_name": r["partner_name"] or "Người học",
            "partner_level": r["partner_level"] or "B1",
            "partner_country": r["partner_country"],
            "is_friend": r["partner_id"] in friend_ids,
            "can_report": can_report
        })

    count_all = len(all_items)
    count_random = sum(1 for x in all_items if x["loai_phien"] == "Ghép cặp")
    count_friend = sum(1 for x in all_items if x["loai_phien"] == "Gọi bạn bè")

    filtered = all_items
    if tab_type == "random":
        filtered = [x for x in filtered if x["loai_phien"] == "Ghép cặp"]
    elif tab_type == "friend":
        filtered = [x for x in filtered if x["loai_phien"] == "Gọi bạn bè"]

    if topic_filter != "all":
        filtered = [x for x in filtered if x["ma_chu_de"] == topic_filter]

    if q:
        filtered = [x for x in filtered if q in x["partner_name"].lower()]

    total_filtered = len(filtered)
    total_pages = max(1, (total_filtered + per_page - 1) // per_page)
    page = min(page, total_pages)
    paged_items = filtered[(page - 1) * per_page : page * per_page]

    return render_template(
        "account/history.html",
        user=user,
        topics=topics,
        sessions=paged_items,
        total_minutes=total_seconds // 60,
        count_all=count_all,
        count_random=count_random,
        count_friend=count_friend,
        unique_partners_count=len(unique_partners),
        tab_type=tab_type,
        topic_filter=topic_filter,
        q=q,
        page=page,
        total_pages=total_pages,
        total_filtered=total_filtered,
        profile_ready=is_profile_complete(user)
    )


# ================= 4. BẢO MẬT & XÁC MINH OTP (ẢNH 4: TK-01-02 & TK-03-04) =================

@profile_bp.route("/security", methods=["GET", "POST"])
@login_required
def security():
    uid = session["user_id"]
    conn = get_db()
    user = conn.execute("SELECT * FROM nguoi_dung WHERE ma_nguoi_dung = ?", (uid,)).fetchone()

    if request.method == "POST":
        action = request.form.get("action")

        if action == "verify_otp":
            digits = [request.form.get(f"otp_{i}", "").strip() for i in range(1, 7)]
            otp_code = "".join(digits)
            if len(otp_code) != 6 or not otp_code.isdigit():
                flash("Vui lòng nhập đủ 6 chữ số OTP.", "danger")
            else:
                code_row = conn.execute("""
                    SELECT * FROM ma_xac_thuc
                    WHERE ma_nguoi_dung = ? AND thoi_diem_dung IS NULL
                    ORDER BY ma_xac_thuc DESC LIMIT 1
                """, (uid,)).fetchone()

                demo_otp = session.get("demo_otp")
                valid = False
                if code_row and hashlib.sha256(otp_code.encode()).hexdigest() == code_row["ma_bam"]:
                    if datetime.now() <= datetime.strptime(code_row["het_han"], "%Y-%m-%d %H:%M:%S"):
                        conn.execute("UPDATE ma_xac_thuc SET thoi_diem_dung = ? WHERE ma_xac_thuc = ?", (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), code_row["ma_xac_thuc"]))
                        valid = True
                elif demo_otp and otp_code == demo_otp:
                    valid = True

                if valid:
                    conn.execute("UPDATE nguoi_dung SET trang_thai_tai_khoan = 'Hoạt động' WHERE ma_nguoi_dung = ?", (uid,))
                    conn.commit()
                    session.pop("demo_otp", None)
                    flash("Xác minh mã OTP thành công!", "success")
                else:
                    flash("Mã OTP không chính xác hoặc đã hết hạn.", "danger")

        elif action == "resend_otp":
            otp = f"{random.randint(100000, 999999)}"
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            conn.execute("""
                INSERT INTO ma_xac_thuc (ma_nguoi_dung, loai_xac_thuc, ma_bam, het_han, ngay_tao)
                VALUES (?, 'Xác minh email', ?, ?, ?)
            """, (uid, hashlib.sha256(otp.encode()).hexdigest(), (datetime.now() + timedelta(minutes=15)).strftime("%Y-%m-%d %H:%M:%S"), now))
            conn.commit()

            sent_ok, err_msg = send_otp_email(user["email"], otp, "xác minh email")
            if sent_ok:
                session.pop("demo_otp", None)
                flash(f"Đã gửi lại mã OTP 6 số tới hộp thư {user['email']}.", "success")
            else:
                session["demo_otp"] = otp
                flash(f"Lỗi gửi email ({err_msg}). Mã OTP dự phòng: {otp}", "info")

        elif action == "change_password":
            old_pw = request.form.get("old_password", "")
            new_pw = request.form.get("new_password", "")
            confirm_pw = request.form.get("confirm_password", "")

            if not user["mat_khau_da_bam"] or not check_password_hash(user["mat_khau_da_bam"], old_pw):
                flash("Mật khẩu hiện tại không đúng.", "danger")
            elif len(new_pw) < 8 or new_pw != confirm_pw:
                flash("Mật khẩu mới phải tối thiểu 8 ký tự và khớp xác nhận.", "danger")
            elif check_password_hash(user["mat_khau_da_bam"], new_pw):
                flash("Mật khẩu mới phải khác mật khẩu cũ.", "danger")
            else:
                conn.execute("UPDATE nguoi_dung SET mat_khau_da_bam = ? WHERE ma_nguoi_dung = ?", (generate_password_hash(new_pw), uid))
                conn.commit()
                flash("Cập nhật mật khẩu thành công!", "success")

        elif action == "logout_other_devices":
            conn.execute("DELETE FROM phien_dang_nhap WHERE ma_nguoi_dung = ? AND dang_hoat_dong = 0", (uid,))
            conn.commit()
            flash("Đã đăng xuất khỏi tất cả thiết bị khác.", "success")

        conn.close()
        return redirect(url_for("profile.security"))

    devices = conn.execute("SELECT * FROM phien_dang_nhap WHERE ma_nguoi_dung = ? ORDER BY dang_hoat_dong DESC", (uid,)).fetchall()
    conn.close()
    return render_template(
        "account/security.html",
        user=user,
        devices=devices,
        demo_otp=session.get("demo_otp", "482915"),
        profile_ready=is_profile_complete(user)
    )


# ================= 5. XEM HỒ SƠ BẠN BÈ / NGƯỜI HỌC KHÁC =================

@profile_bp.route("/user/<int:user_id>")
@login_required
def view(user_id):
    my_uid = session["user_id"]
    if user_id == my_uid:
        return redirect(url_for("profile.profile_view"))

    conn = get_db()
    if is_blocked_between(conn, my_uid, user_id):
        conn.close()
        flash("Không tìm thấy hồ sơ người dùng này.", "danger")
        return redirect(url_for("connect.friends"))

    target = conn.execute(
        "SELECT * FROM nguoi_dung WHERE ma_nguoi_dung = ? AND trang_thai_tai_khoan = 'Hoạt động'",
        (user_id,)
    ).fetchone()
    if not target:
        conn.close()
        flash("Không tìm thấy hồ sơ người dùng này.", "danger")
        return redirect(url_for("connect.friends"))

    push_profile_viewed_notification(conn, my_uid, user_id)

    # Kiểm tra trạng thái bạn bè / hạn chế
    a, b = (my_uid, user_id) if my_uid < user_id else (user_id, my_uid)
    is_friend = False
    is_restricted = False
    try:
        f_row = conn.execute(
            """
            SELECT 1 FROM ban_be
            WHERE ma_nguoi_dung_a = ? AND ma_nguoi_dung_b = ? AND trang_thai = 'Đang hoạt động'
            LIMIT 1
            """,
            (a, b)
        ).fetchone()
        is_friend = bool(f_row)
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass

    try:
        r_row = conn.execute(
            """
            SELECT 1 FROM han_che_ban_be
            WHERE ma_nguoi_han_che = ? AND ma_nguoi_bi_han_che = ?
            LIMIT 1
            """,
            (my_uid, user_id)
        ).fetchone()
        is_restricted = bool(r_row)
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass

    user_topics = conn.execute("""
        SELECT cd.* FROM quan_tam qt JOIN chu_de cd ON qt.ma_chu_de = cd.ma_chu_de
        WHERE qt.ma_nguoi_dung = ? ORDER BY qt.muc_do_uu_tien
    """, (user_id,)).fetchall()
    level_row = conn.execute("SELECT * FROM trinh_do WHERE ma_trinh_do = ?", (target["ma_trinh_do"],)).fetchone()
    goal_row = conn.execute("SELECT * FROM muc_tieu WHERE ma_muc_tieu = ?", (target["ma_muc_tieu"],)).fetchone()
    total_calls = conn.execute("SELECT COUNT(*) FROM tham_gia WHERE ma_nguoi_dung = ?", (user_id,)).fetchone()[0]
    total_friends = conn.execute(
        "SELECT COUNT(*) FROM ban_be WHERE (ma_nguoi_dung_a = ? OR ma_nguoi_dung_b = ?) AND trang_thai = 'Đang hoạt động'",
        (user_id, user_id)
    ).fetchone()[0]
    conn.close()

    return render_template(
        "account/profile.html",
        user=target,
        levels=[],
        goals=[],
        topics=[],
        user_topics=user_topics,
        user_topic_ids=[t["ma_chu_de"] for t in user_topics],
        level_name=level_row["ten_trinh_do"] if level_row else "Chưa cập nhật",
        goal_name=goal_row["ten_muc_tieu"] if goal_row else "Chưa cập nhật",
        dob_display="",
        total_calls=total_calls,
        total_friends=total_friends,
        profile_ready=is_profile_complete(target),
        is_readonly=True,
        is_friend=is_friend,
        is_restricted=is_restricted,
    )


@account_bp.route("/terms")
def terms():
    return render_template("account/legal.html", doc_type="terms")


@account_bp.route("/privacy")
def privacy():
    return render_template("account/legal.html", doc_type="privacy")
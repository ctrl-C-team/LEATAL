import os
import re
import hashlib
import secrets
import random
from datetime import date, datetime, timedelta
from flask import render_template, request, redirect, url_for, flash, session
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from core.database import get_db_connection
from core.mailer import send_email
from . import account_bp

ALLOWED_AVATAR_EXTS = {'jpg', 'jpeg', 'png', 'webp'}
MAX_AVATAR_SIZE = 5 * 1024 * 1024  # 5MB


def tinh_tuoi(ngay_sinh: date) -> int:
    hom_nay = date.today()
    return hom_nay.year - ngay_sinh.year - (
        (hom_nay.month, hom_nay.day) < (ngay_sinh.month, ngay_sinh.day)
    )


@account_bp.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        email = request.form.get('email', '').strip()
        ten_hien_thi = request.form.get('ten_hien_thi', '').strip()
        ngay_sinh_str = request.form.get('ngay_sinh', '').strip()
        mat_khau = request.form.get('mat_khau', '')
        xac_nhan_mk = request.form.get('xac_nhan_mk', '')

        if not all([email, ten_hien_thi, ngay_sinh_str, mat_khau, xac_nhan_mk]):
            flash('Vui lòng điền đầy đủ các trường bắt buộc.', 'danger')
            return render_template('account/register.html')

        if not re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', email):
            flash('Định dạng email không hợp lệ.', 'danger')
            return render_template('account/register.html')

        if len(mat_khau) < 8:
            flash('Mật khẩu phải có ít nhất 8 ký tự.', 'danger')
            return render_template('account/register.html')

        if mat_khau != xac_nhan_mk:
            flash('Mật khẩu xác nhận không khớp.', 'danger')
            return render_template('account/register.html')

        try:
            ngay_sinh = datetime.strptime(ngay_sinh_str, '%Y-%m-%d').date()
        except ValueError:
            flash('Ngày sinh không hợp lệ.', 'danger')
            return render_template('account/register.html')

        if tinh_tuoi(ngay_sinh) < 18:
            flash('Bạn phải đủ 18 tuổi trở lên để đăng ký tài khoản Leatal.', 'warning')
            return render_template('account/register.html')

        email_chuan_hoa = email.lower()
        mat_khau_da_bam = generate_password_hash(mat_khau)

        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                "SELECT ma_nguoi_dung FROM nguoi_dung WHERE email_chuan_hoa = %s",
                (email_chuan_hoa,)
            )
            if cur.fetchone():
                flash('Email này đã được sử dụng. Vui lòng dùng email khác.', 'danger')
                return render_template('account/register.html')

            cur.execute(
                """
                INSERT INTO nguoi_dung (email, email_chuan_hoa, mat_khau_da_bam, ten_hien_thi, ngay_sinh)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING ma_nguoi_dung
                """,
                (email, email_chuan_hoa, mat_khau_da_bam, ten_hien_thi, ngay_sinh)
            )
            ma_nguoi_dung = cur.fetchone()['ma_nguoi_dung']

            cur.execute(
                "INSERT INTO cai_dat_rieng_tu (ma_nguoi_dung) VALUES (%s)",
                (ma_nguoi_dung,)
            )

            conn.commit()
            flash('Đăng ký thành công! Vui lòng đăng nhập để xác minh email.', 'success')
            return redirect(url_for('account.login'))

        except Exception as e:
            conn.rollback()
            flash(f'Lỗi hệ thống khi đăng ký: {e}', 'danger')
            return render_template('account/register.html')
        finally:
            cur.close()
            conn.close()

    return render_template('account/register.html')


@account_bp.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email', '').strip()
        mat_khau = request.form.get('mat_khau', '')

        if not email or not mat_khau:
            flash('Vui lòng nhập đầy đủ email và mật khẩu.', 'danger')
            return render_template('account/login.html')

        email_chuan_hoa = email.lower()
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                """
                SELECT ma_nguoi_dung, ten_hien_thi, mat_khau_da_bam, trang_thai_tai_khoan
                FROM nguoi_dung
                WHERE email_chuan_hoa = %s
                """,
                (email_chuan_hoa,)
            )
            user = cur.fetchone()

            if not user or not user['mat_khau_da_bam'] or not check_password_hash(user['mat_khau_da_bam'], mat_khau):
                flash('Email hoặc mật khẩu không chính xác.', 'danger')
                return render_template('account/login.html')

            if user['trang_thai_tai_khoan'] == 'Đã ẩn danh':
                flash('Tài khoản này đã bị xóa.', 'danger')
                return render_template('account/login.html')

            loai_phien = 'Đầy đủ' if user['trang_thai_tai_khoan'] == 'Hoạt động' else 'Hạn chế'

            ma_bam_ma_lam_moi = secrets.token_hex(32)
            dia_chi_ip = request.remote_addr or '127.0.0.1'
            trinh_duyet = (request.headers.get('User-Agent') or 'Unknown')[:150]
            dau_van_tay = hashlib.sha256(f"{dia_chi_ip}-{trinh_duyet}".encode()).hexdigest()
            het_han = datetime.now() + timedelta(days=7)

            cur.execute(
                """
                INSERT INTO phien_dang_nhap (
                    ma_nguoi_dung, ma_bam_ma_lam_moi, loai_phien,
                    dau_van_tay_thiet_bi, dia_chi_ip, trinh_duyet, het_han
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING ma_phien_dang_nhap
                """,
                (user['ma_nguoi_dung'], ma_bam_ma_lam_moi, loai_phien, dau_van_tay, dia_chi_ip, trinh_duyet, het_han)
            )
            ma_phien = cur.fetchone()['ma_phien_dang_nhap']
            conn.commit()

            session['ma_nguoi_dung'] = user['ma_nguoi_dung']
            session['ten_hien_thi'] = user['ten_hien_thi']
            session['ma_phien_dang_nhap'] = ma_phien
            session['loai_phien'] = loai_phien

            flash(f"Chào mừng {user['ten_hien_thi']} đăng nhập thành công! (Phiên: {loai_phien})", 'success')
            return redirect(url_for('account.profile'))

        except Exception as e:
            conn.rollback()
            flash(f'Lỗi hệ thống khi đăng nhập: {e}', 'danger')
            return render_template('account/login.html')
        finally:
            cur.close()
            conn.close()

    return render_template('account/login.html')


@account_bp.route('/logout')
def logout():
    ma_phien = session.get('ma_phien_dang_nhap')
    if ma_phien:
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                "UPDATE phien_dang_nhap SET thoi_diem_thu_hoi = CURRENT_TIMESTAMP WHERE ma_phien_dang_nhap = %s",
                (ma_phien,)
            )
            conn.commit()
        finally:
            cur.close()
            conn.close()

    session.clear()
    flash('Bạn đã đăng xuất thành công.', 'info')
    return redirect(url_for('account.login'))


@account_bp.route('/verify-email', methods=['GET', 'POST'])
def verify_email():
    if 'ma_nguoi_dung' not in session:
        flash('Vui lòng đăng nhập để xác minh email.', 'warning')
        return redirect(url_for('account.login'))

    if request.method == 'GET' and ('otp_code' not in session or request.args.get('resend') == '1'):
        otp = str(random.randint(100000, 999999))
        session['otp_code'] = otp

        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute("SELECT email FROM nguoi_dung WHERE ma_nguoi_dung = %s", (session['ma_nguoi_dung'],))
            row = cur.fetchone()
            user_email = row['email'] if row else None
        finally:
            cur.close()
            conn.close()

        if user_email:
            try:
                da_gui = send_email(
                    user_email,
                    "[LEATAL] Mã OTP xác minh tài khoản",
                    f"Xin chào,\n\nMã OTP xác minh email của bạn là: {otp}\nVui lòng không chia sẻ mã này cho bất kỳ ai."
                )
                if da_gui:
                    flash(f'Mã OTP đã được gửi đến email {user_email}. Vui lòng kiểm tra hộp thư!', 'info')
                else:
                    flash(f'[Mô phỏng gửi Email] Mã OTP của bạn là: {otp}', 'info')
            except Exception as e:
                flash(f'Không gửi được email thật ({e}). Mã OTP tạm: {otp}', 'warning')

    if request.method == 'POST':
        otp_nhap = request.form.get('otp', '').strip()
        if otp_nhap != session.get('otp_code'):
            flash('Mã OTP không chính xác. Vui lòng thử lại.', 'danger')
            return render_template('account/verify_email.html')

        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                "UPDATE nguoi_dung SET trang_thai_tai_khoan = 'Hoạt động' WHERE ma_nguoi_dung = %s",
                (session['ma_nguoi_dung'],)
            )
            if session.get('ma_phien_dang_nhap'):
                cur.execute(
                    "UPDATE phien_dang_nhap SET loai_phien = 'Đầy đủ' WHERE ma_phien_dang_nhap = %s",
                    (session['ma_phien_dang_nhap'],)
                )
            conn.commit()

            session.pop('otp_code', None)
            session['loai_phien'] = 'Đầy đủ'
            flash('Xác minh email thành công! Tài khoản của bạn đã ở trạng thái Hoạt động.', 'success')
            return redirect(url_for('account.profile'))
        except Exception as e:
            conn.rollback()
            flash(f'Lỗi hệ thống khi xác minh: {e}', 'danger')
        finally:
            cur.close()
            conn.close()

    return render_template('account/verify_email.html')


@account_bp.route('/terms', methods=['GET', 'POST'])
def terms():
    if 'ma_nguoi_dung' not in session:
        flash('Vui lòng đăng nhập để tiếp tục.', 'warning')
        return redirect(url_for('account.login'))

    conn = get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT dk.ma_dieu_khoan, dk.loai_van_ban, dk.phien_ban, dk.noi_dung
            FROM dieu_khoan dk
            WHERE dk.trang_thai = 'Hiệu lực'
              AND NOT EXISTS (
                  SELECT 1 FROM dong_y dy
                  WHERE dy.ma_nguoi_dung = %s AND dy.ma_dieu_khoan = dk.ma_dieu_khoan
              )
            ORDER BY dk.ma_dieu_khoan
            """,
            (session['ma_nguoi_dung'],)
        )
        chua_dong_y = cur.fetchall()

        if request.method == 'POST':
            if request.form.get('dong_y_tat_ca') != 'on':
                flash('Bạn cần tích chọn đồng ý với tất cả văn bản để tiếp tục sử dụng Leatal.', 'warning')
                return render_template('account/terms.html', danh_sach_dk=chua_dong_y)

            dia_chi_ip = request.remote_addr or '127.0.0.1'
            for dk in chua_dong_y:
                cur.execute(
                    """
                    INSERT INTO dong_y (ma_nguoi_dung, ma_dieu_khoan, dia_chi_ip)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (ma_nguoi_dung, ma_dieu_khoan) DO NOTHING
                    """,
                    (session['ma_nguoi_dung'], dk['ma_dieu_khoan'], dia_chi_ip)
                )
            conn.commit()
            flash('Cảm ơn bạn đã xác nhận Điều khoản & Chính sách!', 'success')
            return redirect(url_for('account.profile'))

        return render_template('account/terms.html', danh_sach_dk=chua_dong_y)
    except Exception as e:
        conn.rollback()
        flash(f'Lỗi hệ thống: {e}', 'danger')
        return redirect(url_for('account.profile'))
    finally:
        cur.close()
        conn.close()


@account_bp.route('/profile', methods=['GET', 'POST'])
def profile():
    if 'ma_nguoi_dung' not in session:
        flash('Vui lòng đăng nhập để xem hồ sơ.', 'warning')
        return redirect(url_for('account.login'))

    conn = get_db_connection()
    cur = conn.cursor()
    try:
        if request.method == 'POST':
            ten_hien_thi = request.form.get('ten_hien_thi', '').strip()
            gioi_tinh = request.form.get('gioi_tinh', '').strip() or None
            ngay_sinh_str = request.form.get('ngay_sinh', '').strip()
            ma_trinh_do = request.form.get('ma_trinh_do', '').strip() or None
            ma_muc_tieu = request.form.get('ma_muc_tieu', '').strip() or None
            ma_quoc_gia = request.form.get('ma_quoc_gia', '').strip().upper() or None
            gioi_thieu = request.form.get('gioi_thieu', '').strip() or None
            chu_de_ids = request.form.getlist('chu_de')

            if not ten_hien_thi or not ngay_sinh_str:
                flash('Tên hiển thị và ngày sinh không được để trống.', 'danger')
            elif gioi_thieu and len(gioi_thieu) > 300:
                flash('Đoạn giới thiệu (Bio) tối đa 300 ký tự.', 'danger')
            else:
                try:
                    ngay_sinh = datetime.strptime(ngay_sinh_str, '%Y-%m-%d').date()
                    if tinh_tuoi(ngay_sinh) < 18:
                        flash('Ngày sinh không hợp lệ (yêu cầu đủ 18 tuổi).', 'warning')
                        return redirect(url_for('account.profile'))
                except ValueError:
                    flash('Định dạng ngày sinh không hợp lệ.', 'danger')
                    return redirect(url_for('account.profile'))

                anh_dai_dien_path = None
                file_anh = request.files.get('anh_dai_dien')
                if file_anh and file_anh.filename:
                    ext = file_anh.filename.rsplit('.', 1)[-1].lower() if '.' in file_anh.filename else ''
                    if ext not in ALLOWED_AVATAR_EXTS:
                        flash('Ảnh đại diện chỉ hỗ trợ định dạng JPG, PNG hoặc WebP.', 'danger')
                        return redirect(url_for('account.profile'))

                    file_anh.seek(0, os.SEEK_END)
                    size = file_anh.tell()
                    file_anh.seek(0)
                    if size > MAX_AVATAR_SIZE:
                        flash('Dung lượng ảnh đại diện tối đa 5MB.', 'danger')
                        return redirect(url_for('account.profile'))

                    upload_dir = os.path.join('static', 'uploads', 'avatars')
                    os.makedirs(upload_dir, exist_ok=True)
                    filename = secure_filename(f"user_{session['ma_nguoi_dung']}.{ext}")
                    file_anh.save(os.path.join(upload_dir, filename))
                    anh_dai_dien_path = f"/static/uploads/avatars/{filename}"

                if anh_dai_dien_path:
                    cur.execute(
                        """
                        UPDATE nguoi_dung
                        SET ten_hien_thi = %s, gioi_tinh = %s, ngay_sinh = %s,
                            ma_trinh_do = %s, ma_muc_tieu = %s, ma_quoc_gia = %s,
                            gioi_thieu = %s, anh_dai_dien = %s
                        WHERE ma_nguoi_dung = %s
                        """,
                        (ten_hien_thi, gioi_tinh, ngay_sinh, ma_trinh_do, ma_muc_tieu,
                         ma_quoc_gia, gioi_thieu, anh_dai_dien_path, session['ma_nguoi_dung'])
                    )
                else:
                    cur.execute(
                        """
                        UPDATE nguoi_dung
                        SET ten_hien_thi = %s, gioi_tinh = %s, ngay_sinh = %s,
                            ma_trinh_do = %s, ma_muc_tieu = %s, ma_quoc_gia = %s,
                            gioi_thieu = %s
                        WHERE ma_nguoi_dung = %s
                        """,
                        (ten_hien_thi, gioi_tinh, ngay_sinh, ma_trinh_do, ma_muc_tieu,
                         ma_quoc_gia, gioi_thieu, session['ma_nguoi_dung'])
                    )

                cur.execute("DELETE FROM quan_tam WHERE ma_nguoi_dung = %s", (session['ma_nguoi_dung'],))
                for idx, ma_cd in enumerate(chu_de_ids, start=1):
                    cur.execute(
                        "INSERT INTO quan_tam (ma_nguoi_dung, ma_chu_de, muc_do_uu_tien) VALUES (%s, %s, %s)",
                        (session['ma_nguoi_dung'], ma_cd, idx)
                    )

                conn.commit()
                session['ten_hien_thi'] = ten_hien_thi
                flash('Cập nhật hồ sơ thành công!', 'success')
                return redirect(url_for('account.profile'))

        cur.execute(
            """
            SELECT email, ten_hien_thi, gioi_tinh, ngay_sinh, ma_trinh_do,
                   ma_muc_tieu, ma_quoc_gia, anh_dai_dien, gioi_thieu, trang_thai_tai_khoan
            FROM nguoi_dung
            WHERE ma_nguoi_dung = %s
            """,
            (session['ma_nguoi_dung'],)
        )
        user = cur.fetchone()

        nhom_tuoi_hien_tai = None
        if user and user['ngay_sinh']:
            tuoi = tinh_tuoi(user['ngay_sinh'])
            cur.execute(
                """
                SELECT ten_nhom FROM nhom_tuoi
                WHERE trang_thai = 'Hiện' AND tu_tuoi <= %s AND (den_tuoi IS NULL OR den_tuoi >= %s)
                LIMIT 1
                """,
                (tuoi, tuoi)
            )
            row_nt = cur.fetchone()
            nhom_tuoi_hien_tai = row_nt['ten_nhom'] if row_nt else f"{tuoi} tuổi"

        ho_so_day_du = all([
            user['ten_hien_thi'], user['gioi_tinh'], user['ngay_sinh'],
            user['ma_trinh_do'], user['ma_muc_tieu']
        ])

        cur.execute("SELECT ma_trinh_do, ten_trinh_do FROM trinh_do WHERE trang_thai = 'Hiện' ORDER BY thu_tu")
        ds_trinh_do = cur.fetchall()

        cur.execute("SELECT ma_muc_tieu, ten_muc_tieu FROM muc_tieu WHERE trang_thai = 'Hiện'")
        ds_muc_tieu = cur.fetchall()

        cur.execute("SELECT ma_chu_de, ten_tieng_viet, ten_tieng_anh FROM chu_de WHERE trang_thai = 'Hiện'")
        ds_chu_de = cur.fetchall()

        cur.execute("SELECT ma_chu_de FROM quan_tam WHERE ma_nguoi_dung = %s", (session['ma_nguoi_dung'],))
        chu_de_da_chon = {row['ma_chu_de'] for row in cur.fetchall()}

        return render_template(
            'account/profile.html',
            user=user,
            nhom_tuoi=nhom_tuoi_hien_tai,
            ho_so_day_du=ho_so_day_du,
            ds_trinh_do=ds_trinh_do,
            ds_muc_tieu=ds_muc_tieu,
            ds_chu_de=ds_chu_de,
            chu_de_da_chon=chu_de_da_chon
        )
    except Exception as e:
        conn.rollback()
        flash(f'Lỗi hệ thống: {e}', 'danger')
        return redirect(url_for('account.login'))
    finally:
        cur.close()
        conn.close()


@account_bp.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    step = request.args.get('step', 'request')

    if request.method == 'POST':
        action = request.form.get('action')

        if action == 'send_otp':
            email = request.form.get('email', '').strip().lower()
            conn = get_db_connection()
            cur = conn.cursor()
            try:
                cur.execute(
                    "SELECT ma_nguoi_dung FROM nguoi_dung WHERE email_chuan_hoa = %s AND trang_thai_tai_khoan != 'Đã ẩn danh'",
                    (email,)
                )
                user = cur.fetchone()
                if user:
                    otp = str(random.randint(100000, 999999))
                    ma_bam = hashlib.sha256(otp.encode()).hexdigest()
                    het_han = datetime.now() + timedelta(minutes=15)
                    cur.execute(
                        """
                        INSERT INTO ma_xac_thuc (ma_nguoi_dung, loai_xac_thuc, ma_bam, het_han)
                        VALUES (%s, 'Đặt lại mật khẩu', %s, %s)
                        """,
                        (user['ma_nguoi_dung'], ma_bam, het_han)
                    )
                    conn.commit()
                    session['reset_email'] = email

                    try:
                        da_gui = send_email(
                            email,
                            "[LEATAL] Mã xác nhận đặt lại mật khẩu",
                            f"Xin chào,\n\nMã OTP đặt lại mật khẩu của bạn là: {otp}\nMã có hiệu lực trong 15 phút."
                        )
                        if da_gui:
                            flash('Nếu email tồn tại trong hệ thống, mã xác nhận đã được gửi đến hộp thư của bạn.', 'info')
                        else:
                            flash(f'[Mô phỏng gửi Email] Mã đặt lại mật khẩu (hạn 15 phút): {otp}', 'info')
                    except Exception as e:
                        flash(f'Lỗi gửi email ({e}). Mã OTP tạm: {otp}', 'warning')
                else:
                    flash('Nếu email tồn tại trong hệ thống, mã xác nhận đã được gửi.', 'info')
                return redirect(url_for('account.forgot_password', step='reset'))
            except Exception as e:
                conn.rollback()
                flash(f'Lỗi hệ thống: {e}', 'danger')
            finally:
                cur.close()
                conn.close()

        elif action == 'reset_password':
            email = request.form.get('email', '').strip().lower()
            otp = request.form.get('otp', '').strip()
            mat_khau_moi = request.form.get('mat_khau_moi', '')
            xac_nhan_mk = request.form.get('xac_nhan_mk', '')

            if len(mat_khau_moi) < 6:
                flash('Mật khẩu mới phải có ít nhất 6 ký tự.', 'danger')
                return render_template('account/forgot_password.html', step='reset', email=email)
            if mat_khau_moi != xac_nhan_mk:
                flash('Xác nhận mật khẩu mới không khớp.', 'danger')
                return render_template('account/forgot_password.html', step='reset', email=email)

            conn = get_db_connection()
            cur = conn.cursor()
            try:
                cur.execute("SELECT ma_nguoi_dung FROM nguoi_dung WHERE email_chuan_hoa = %s", (email,))
                user = cur.fetchone()
                if not user:
                    flash('Mã xác nhận không hợp lệ hoặc đã hết hạn.', 'danger')
                    return render_template('account/forgot_password.html', step='reset', email=email)

                ma_bam = hashlib.sha256(otp.encode()).hexdigest()
                cur.execute(
                    """
                    SELECT ma_xac_thuc FROM ma_xac_thuc
                    WHERE ma_nguoi_dung = %s
                      AND loai_xac_thuc = 'Đặt lại mật khẩu'
                      AND ma_bam = %s
                      AND thoi_diem_dung IS NULL
                      AND het_han > CURRENT_TIMESTAMP
                    ORDER BY ngay_tao DESC LIMIT 1
                    """,
                    (user['ma_nguoi_dung'], ma_bam)
                )
                token_row = cur.fetchone()
                if not token_row:
                    flash('Mã xác nhận không đúng hoặc đã hết hạn.', 'danger')
                    return render_template('account/forgot_password.html', step='reset', email=email)

                cur.execute(
                    "UPDATE nguoi_dung SET mat_khau_da_bam = %s WHERE ma_nguoi_dung = %s",
                    (generate_password_hash(mat_khau_moi), user['ma_nguoi_dung'])
                )
                cur.execute(
                    "UPDATE ma_xac_thuc SET thoi_diem_dung = CURRENT_TIMESTAMP WHERE ma_xac_thuc = %s",
                    (token_row['ma_xac_thuc'],)
                )
                cur.execute(
                    "UPDATE phien_dang_nhap SET thoi_diem_thu_hoi = CURRENT_TIMESTAMP WHERE ma_nguoi_dung = %s AND thoi_diem_thu_hoi IS NULL",
                    (user['ma_nguoi_dung'],)
                )
                conn.commit()
                session.pop('reset_email', None)
                flash('Đặt lại mật khẩu thành công! Vui lòng đăng nhập lại.', 'success')
                return redirect(url_for('account.login'))
            except Exception as e:
                conn.rollback()
                flash(f'Lỗi hệ thống: {e}', 'danger')
            finally:
                cur.close()
                conn.close()

    return render_template('account/forgot_password.html', step=step, email=session.get('reset_email', ''))


@account_bp.route('/change-password', methods=['GET', 'POST'])
def change_password():
    if 'ma_nguoi_dung' not in session:
        flash('Vui lòng đăng nhập để đổi mật khẩu.', 'warning')
        return redirect(url_for('account.login'))

    if request.method == 'POST':
        mk_hien_tai = request.form.get('mk_hien_tai', '')
        mk_moi = request.form.get('mk_moi', '')
        xac_nhan_mk = request.form.get('xac_nhan_mk', '')

        if len(mk_moi) < 6:
            flash('Mật khẩu mới phải có ít nhất 6 ký tự.', 'danger')
            return render_template('account/change_password.html')
        if mk_moi != xac_nhan_mk:
            flash('Xác nhận mật khẩu mới không khớp.', 'danger')
            return render_template('account/change_password.html')
        if mk_moi == mk_hien_tai:
            flash('Mật khẩu mới phải khác mật khẩu hiện tại.', 'warning')
            return render_template('account/change_password.html')

        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute("SELECT mat_khau_da_bam FROM nguoi_dung WHERE ma_nguoi_dung = %s", (session['ma_nguoi_dung'],))
            user = cur.fetchone()
            if not user or not user['mat_khau_da_bam'] or not check_password_hash(user['mat_khau_da_bam'], mk_hien_tai):
                flash('Mật khẩu hiện tại không chính xác.', 'danger')
                return render_template('account/change_password.html')

            cur.execute(
                "UPDATE nguoi_dung SET mat_khau_da_bam = %s WHERE ma_nguoi_dung = %s",
                (generate_password_hash(mk_moi), session['ma_nguoi_dung'])
            )
            cur.execute(
                """
                UPDATE phien_dang_nhap
                SET thoi_diem_thu_hoi = CURRENT_TIMESTAMP
                WHERE ma_nguoi_dung = %s
                  AND ma_phien_dang_nhap != %s
                  AND thoi_diem_thu_hoi IS NULL
                """,
                (session['ma_nguoi_dung'], session.get('ma_phien_dang_nhap', 0))
            )
            conn.commit()
            flash('Đổi mật khẩu thành công!', 'success')
            return redirect(url_for('account.profile'))
        except Exception as e:
            conn.rollback()
            flash(f'Lỗi hệ thống: {e}', 'danger')
        finally:
            cur.close()
            conn.close()

    return render_template('account/change_password.html')
@account_bp.route('/change-email', methods=['GET', 'POST'])
def change_email():
    if 'ma_nguoi_dung' not in session:
        flash('Vui lòng đăng nhập để đổi email.', 'warning')
        return redirect(url_for('account.login'))

    step = request.args.get('step', 'request')

    if request.method == 'POST':
        action = request.form.get('action')

        # Bước 1: Kiểm tra mật khẩu hiện tại, email mới & gửi OTP
        if action == 'request_otp':
            email_moi = request.form.get('email_moi', '').strip()
            mat_khau = request.form.get('mat_khau', '')

            if not email_moi or not mat_khau:
                flash('Vui lòng nhập đầy đủ email mới và mật khẩu hiện tại.', 'danger')
                return render_template('account/change_email.html', step='request')

            if not re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', email_moi):
                flash('Định dạng email mới không hợp lệ.', 'danger')
                return render_template('account/change_email.html', step='request')

            email_chuan_hoa = email_moi.lower()
            conn = get_db_connection()
            cur = conn.cursor()
            try:
                cur.execute(
                    "SELECT email_chuan_hoa, mat_khau_da_bam FROM nguoi_dung WHERE ma_nguoi_dung = %s",
                    (session['ma_nguoi_dung'],)
                )
                user = cur.fetchone()
                if not user or not user['mat_khau_da_bam'] or not check_password_hash(user['mat_khau_da_bam'], mat_khau):
                    flash('Mật khẩu hiện tại không chính xác.', 'danger')
                    return render_template('account/change_email.html', step='request')

                if user['email_chuan_hoa'] == email_chuan_hoa:
                    flash('Email mới trùng với email hiện tại của bạn.', 'warning')
                    return render_template('account/change_email.html', step='request')

                cur.execute(
                    "SELECT ma_nguoi_dung FROM nguoi_dung WHERE email_chuan_hoa = %s",
                    (email_chuan_hoa,)
                )
                if cur.fetchone():
                    flash('Email mới này đã được tài khoản khác sử dụng.', 'danger')
                    return render_template('account/change_email.html', step='request')

                otp = str(random.randint(100000, 999999))
                session['pending_new_email'] = email_moi
                session['change_email_otp'] = otp
                session['change_email_exp'] = (datetime.now() + timedelta(minutes=15)).timestamp()

                try:
                    da_gui = send_email(
                        email_moi,
                        "[LEATAL] Mã OTP xác nhận đổi email",
                        f"Xin chào,\n\nMã OTP xác nhận đổi email mới của bạn là: {otp}\nMã có hiệu lực trong 15 phút."
                    )
                    if da_gui:
                        flash(f'Mã OTP đã được gửi đến {email_moi}. Vui lòng kiểm tra hộp thư!', 'info')
                    else:
                        flash(f'[Mô phỏng gửi Email] Mã OTP đổi email ({email_moi}): {otp}', 'info')
                except Exception as e:
                    flash(f'Không gửi được email thật ({e}). Mã OTP tạm: {otp}', 'warning')

                return redirect(url_for('account.change_email', step='confirm'))
            except Exception as e:
                flash(f'Lỗi hệ thống: {e}', 'danger')
            finally:
                cur.close()
                conn.close()

        # Bước 2: Xác nhận OTP và cập nhật email mới vào CSDL
        elif action == 'confirm_otp':
            otp_nhap = request.form.get('otp', '').strip()
            email_moi = session.get('pending_new_email')
            otp_dung = session.get('change_email_otp')
            exp = session.get('change_email_exp', 0)

            if not email_moi or not otp_dung:
                flash('Phiên đổi email không tồn tại. Vui lòng thực hiện lại.', 'warning')
                return redirect(url_for('account.change_email'))

            if datetime.now().timestamp() > exp:
                flash('Mã OTP đã hết hạn. Vui lòng yêu cầu mã mới.', 'danger')
                return redirect(url_for('account.change_email'))

            if otp_nhap != otp_dung:
                flash('Mã OTP không chính xác. Vui lòng thử lại.', 'danger')
                return render_template('account/change_email.html', step='confirm', email_moi=email_moi)

            conn = get_db_connection()
            cur = conn.cursor()
            try:
                cur.execute(
                    """
                    UPDATE nguoi_dung
                    SET email = %s, email_chuan_hoa = %s
                    WHERE ma_nguoi_dung = %s
                    """,
                    (email_moi, email_moi.lower(), session['ma_nguoi_dung'])
                )
                conn.commit()
                session.pop('pending_new_email', None)
                session.pop('change_email_otp', None)
                session.pop('change_email_exp', None)

                flash('Đổi địa chỉ email thành công!', 'success')
                return redirect(url_for('account.profile'))
            except Exception as e:
                conn.rollback()
                flash(f'Lỗi hệ thống khi cập nhật email: {e}', 'danger')
            finally:
                cur.close()
                conn.close()

    return render_template(
        'account/change_email.html',
        step=step,
        email_moi=session.get('pending_new_email', '')
    )
@account_bp.route('/privacy', methods=['GET', 'POST'])
def privacy():
    if 'ma_nguoi_dung' not in session:
        flash('Vui lòng đăng nhập để cài đặt quyền riêng tư.', 'warning')
        return redirect(url_for('account.login'))

    conn = get_db_connection()
    cur = conn.cursor()
    try:
        if request.method == 'POST':
            hien_anh_dai_dien = request.form.get('hien_anh_dai_dien') == 'on'
            hien_gioi_thieu = request.form.get('hien_gioi_thieu') == 'on'
            hien_quoc_gia = request.form.get('hien_quoc_gia') == 'on'
            hien_nhom_tuoi = request.form.get('hien_nhom_tuoi') == 'on'
            hien_chu_de = request.form.get('hien_chu_de') == 'on'
            hien_trang_thai_truc_tuyen = request.form.get('hien_trang_thai_truc_tuyen') == 'on'

            cur.execute(
                """
                INSERT INTO cai_dat_rieng_tu (
                    ma_nguoi_dung, hien_anh_dai_dien, hien_gioi_thieu,
                    hien_quoc_gia, hien_nhom_tuoi, hien_chu_de, hien_trang_thai_truc_tuyen
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (ma_nguoi_dung) DO UPDATE SET
                    hien_anh_dai_dien = EXCLUDED.hien_anh_dai_dien,
                    hien_gioi_thieu = EXCLUDED.hien_gioi_thieu,
                    hien_quoc_gia = EXCLUDED.hien_quoc_gia,
                    hien_nhom_tuoi = EXCLUDED.hien_nhom_tuoi,
                    hien_chu_de = EXCLUDED.hien_chu_de,
                    hien_trang_thai_truc_tuyen = EXCLUDED.hien_trang_thai_truc_tuyen
                """,
                (
                    session['ma_nguoi_dung'], hien_anh_dai_dien, hien_gioi_thieu,
                    hien_quoc_gia, hien_nhom_tuoi, hien_chu_de, hien_trang_thai_truc_tuyen
                )
            )
            conn.commit()
            flash('Đã lưu cài đặt quyền riêng tư!', 'success')
            return redirect(url_for('account.privacy'))

        cur.execute(
            """
            SELECT hien_anh_dai_dien, hien_gioi_thieu, hien_quoc_gia,
                   hien_nhom_tuoi, hien_chu_de, hien_trang_thai_truc_tuyen
            FROM cai_dat_rieng_tu
            WHERE ma_nguoi_dung = %s
            """,
            (session['ma_nguoi_dung'],)
        )
        settings = cur.fetchone()
        if not settings:
            settings = {
                'hien_anh_dai_dien': False,
                'hien_gioi_thieu': False,
                'hien_quoc_gia': False,
                'hien_nhom_tuoi': True,
                'hien_chu_de': True,
                'hien_trang_thai_truc_tuyen': False,
            }

        return render_template('account/privacy.html', settings=settings)
    except Exception as e:
        conn.rollback()
        flash(f'Lỗi hệ thống: {e}', 'danger')
        return redirect(url_for('account.profile'))
    finally:
        cur.close()
        conn.close()
# ============================================================================
# 1. CÀI ĐẶT THÔNG BÁO (TK-04-02)
# ============================================================================
@account_bp.route('/notifications', methods=['GET', 'POST'])
def notifications():
    if 'ma_nguoi_dung' not in session:
        flash('Vui lòng đăng nhập để cài đặt thông báo.', 'warning')
        return redirect(url_for('account.login'))

    conn = get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute("SELECT ma_nhom_thong_bao, ten_nhom, bat_buoc FROM nhom_thong_bao ORDER BY bat_buoc DESC, ma_nhom_thong_bao")
        ds_nhom = cur.fetchall()

        if request.method == 'POST':
            for nhom in ds_nhom:
                ma = nhom['ma_nhom_thong_bao']
                # Nhóm bắt buộc (VD: SECURITY) luôn bật
                bat = True if nhom['bat_buoc'] else (request.form.get(f'nhom_{ma}') == 'on')
                cur.execute(
                    """
                    INSERT INTO cai_dat_thong_bao (ma_nguoi_dung, ma_nhom_thong_bao, bat)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (ma_nguoi_dung, ma_nhom_thong_bao) DO UPDATE SET bat = EXCLUDED.bat
                    """,
                    (session['ma_nguoi_dung'], ma, bat)
                )
            conn.commit()
            flash('Đã lưu cài đặt thông báo!', 'success')
            return redirect(url_for('account.notifications'))

        cur.execute(
            "SELECT ma_nhom_thong_bao, bat FROM cai_dat_thong_bao WHERE ma_nguoi_dung = %s",
            (session['ma_nguoi_dung'],)
        )
        cai_dat_map = {row['ma_nhom_thong_bao']: row['bat'] for row in cur.fetchall()}

        return render_template('account/notifications.html', ds_nhom=ds_nhom, cai_dat_map=cai_dat_map)
    except Exception as e:
        conn.rollback()
        flash(f'Lỗi hệ thống: {e}', 'danger')
        return redirect(url_for('account.profile'))
    finally:
        cur.close()
        conn.close()


# ============================================================================
# 2. ĐỔI NGÔN NGỮ GIAO DIỆN (TK-04-03)
# ============================================================================
@account_bp.route('/language', methods=['GET', 'POST'])
def language():
    if 'ma_nguoi_dung' not in session:
        flash('Vui lòng đăng nhập để đổi ngôn ngữ.', 'warning')
        return redirect(url_for('account.login'))

    conn = get_db_connection()
    cur = conn.cursor()
    try:
        if request.method == 'POST':
            ngon_ngu = request.form.get('ngon_ngu_giao_dien', 'Tiếng Việt')
            if ngon_ngu not in ('Tiếng Việt', 'Tiếng Anh'):
                flash('Ngôn ngữ không hợp lệ.', 'danger')
                return redirect(url_for('account.language'))

            cur.execute(
                "UPDATE nguoi_dung SET ngon_ngu_giao_dien = %s WHERE ma_nguoi_dung = %s",
                (ngon_ngu, session['ma_nguoi_dung'])
            )
            conn.commit()
            session['ngon_ngu_giao_dien'] = ngon_ngu
            flash(f'Đã chuyển ngôn ngữ giao diện sang {ngon_ngu}!', 'success')
            return redirect(url_for('account.language'))

        cur.execute("SELECT ngon_ngu_giao_dien FROM nguoi_dung WHERE ma_nguoi_dung = %s", (session['ma_nguoi_dung'],))
        row = cur.fetchone()
        ngon_ngu_hien_tai = row['ngon_ngu_giao_dien'] if row else 'Tiếng Việt'
        return render_template('account/language.html', ngon_ngu_hien_tai=ngon_ngu_hien_tai)
    except Exception as e:
        conn.rollback()
        flash(f'Lỗi hệ thống: {e}', 'danger')
        return redirect(url_for('account.profile'))
    finally:
        cur.close()
        conn.close()


# ============================================================================
# 3. QUẢN LÝ PHIÊN ĐĂNG NHẬP (TK-03-01)
# ============================================================================
@account_bp.route('/sessions', methods=['GET', 'POST'])
def sessions():
    if 'ma_nguoi_dung' not in session:
        flash('Vui lòng đăng nhập để quản lý phiên đăng nhập.', 'warning')
        return redirect(url_for('account.login'))

    ma_phien_hien_tai = session.get('ma_phien_dang_nhap')
    conn = get_db_connection()
    cur = conn.cursor()
    try:
        if request.method == 'POST':
            action = request.form.get('action')
            if action == 'revoke_one':
                ma_phien_xoa = request.form.get('ma_phien')
                if ma_phien_xoa and str(ma_phien_xoa) != str(ma_phien_hien_tai):
                    cur.execute(
                        """
                        UPDATE phien_dang_nhap
                        SET thoi_diem_thu_hoi = CURRENT_TIMESTAMP
                        WHERE ma_phien_dang_nhap = %s AND ma_nguoi_dung = %s
                        """,
                        (ma_phien_xoa, session['ma_nguoi_dung'])
                    )
                    conn.commit()
                    flash('Đã đăng xuất thiết bị được chọn.', 'success')
            elif action == 'revoke_others':
                cur.execute(
                    """
                    UPDATE phien_dang_nhap
                    SET thoi_diem_thu_hoi = CURRENT_TIMESTAMP
                    WHERE ma_nguoi_dung = %s
                      AND ma_phien_dang_nhap != %s
                      AND thoi_diem_thu_hoi IS NULL
                    """,
                    (session['ma_nguoi_dung'], ma_phien_hien_tai or 0)
                )
                conn.commit()
                flash('Đã đăng xuất tất cả các thiết bị khác.', 'success')
            return redirect(url_for('account.sessions'))

        cur.execute(
            """
            SELECT ma_phien_dang_nhap, loai_phien, dia_chi_ip, trinh_duyet, ngay_tao, het_han
            FROM phien_dang_nhap
            WHERE ma_nguoi_dung = %s
              AND thoi_diem_thu_hoi IS NULL
              AND het_han > CURRENT_TIMESTAMP
            ORDER BY ngay_tao DESC
            """,
            (session['ma_nguoi_dung'],)
        )
        ds_phien = cur.fetchall()
        return render_template('account/sessions.html', ds_phien=ds_phien, ma_phien_hien_tai=ma_phien_hien_tai)
    except Exception as e:
        conn.rollback()
        flash(f'Lỗi hệ thống: {e}', 'danger')
        return redirect(url_for('account.profile'))
    finally:
        cur.close()
        conn.close()


# ============================================================================
# 4. YÊU CẦU XÓA / HỦY XÓA TÀI KHOẢN (TK-03-06)
# ============================================================================
@account_bp.route('/delete-account', methods=['GET', 'POST'])
def delete_account():
    if 'ma_nguoi_dung' not in session:
        flash('Vui lòng đăng nhập để thực hiện thao tác này.', 'warning')
        return redirect(url_for('account.login'))

    conn = get_db_connection()
    cur = conn.cursor()
    try:
        # Lấy số ngày chờ xóa từ bảng tham_so (mặc định 90 ngày)
        cur.execute("SELECT gia_tri FROM tham_so WHERE ma_tham_so = 'ACCOUNT_DELETE_GRACE_DAYS'")
        row_ts = cur.fetchone()
        so_ngay_cho = int(row_ts['gia_tri']) if row_ts else 90

        cur.execute(
            "SELECT trang_thai_tai_khoan, ngay_yeu_cau_xoa, mat_khau_da_bam FROM nguoi_dung WHERE ma_nguoi_dung = %s",
            (session['ma_nguoi_dung'],)
        )
        user = cur.fetchone()

        if request.method == 'POST':
            action = request.form.get('action')

            if action == 'request_delete':
                mat_khau = request.form.get('mat_khau', '')
                if not user['mat_khau_da_bam'] or not check_password_hash(user['mat_khau_da_bam'], mat_khau):
                    flash('Mật khẩu xác nhận không chính xác.', 'danger')
                    return redirect(url_for('account.delete_account'))

                cur.execute(
                    """
                    UPDATE nguoi_dung
                    SET trang_thai_tai_khoan = 'Chờ xóa', ngay_yeu_cau_xoa = CURRENT_TIMESTAMP
                    WHERE ma_nguoi_dung = %s
                    """,
                    (session['ma_nguoi_dung'],)
                )
                # Thu hồi toàn bộ phiên đăng nhập
                cur.execute(
                    "UPDATE phien_dang_nhap SET thoi_diem_thu_hoi = CURRENT_TIMESTAMP WHERE ma_nguoi_dung = %s AND thoi_diem_thu_hoi IS NULL",
                    (session['ma_nguoi_dung'],)
                )
                conn.commit()
                session.clear()
                flash(f'Tài khoản đã chuyển sang trạng thái Chờ xóa ({so_ngay_cho} ngày). Bạn có thể đăng nhập lại trong thời gian này để hủy yêu cầu.', 'warning')
                return redirect(url_for('account.login'))

            elif action == 'cancel_delete':
                cur.execute(
                    """
                    UPDATE nguoi_dung
                    SET trang_thai_tai_khoan = 'Hoạt động', ngay_yeu_cau_xoa = NULL
                    WHERE ma_nguoi_dung = %s
                    """,
                    (session['ma_nguoi_dung'],)
                )
                if session.get('ma_phien_dang_nhap'):
                    cur.execute(
                        "UPDATE phien_dang_nhap SET loai_phien = 'Đầy đủ' WHERE ma_phien_dang_nhap = %s",
                        (session['ma_phien_dang_nhap'],)
                    )
                conn.commit()
                session['loai_phien'] = 'Đầy đủ'
                flash('Đã hủy yêu cầu xóa tài khoản. Tài khoản hoạt động trở lại bình thường!', 'success')
                return redirect(url_for('account.profile'))

        return render_template('account/delete_account.html', user=user, so_ngay_cho=so_ngay_cho)
    except Exception as e:
        conn.rollback()
        flash(f'Lỗi hệ thống: {e}', 'danger')
        return redirect(url_for('account.profile'))
    finally:
        cur.close()
        conn.close()
# ============================================================================
# 5. LỊCH SỬ PHIÊN LUYỆN TẬP (TK-06-01)
# ============================================================================
@account_bp.route('/history')
def history():
    if 'ma_nguoi_dung' not in session:
        flash('Vui lòng đăng nhập để xem lịch sử luyện tập.', 'warning')
        return redirect(url_for('account.login'))

    loai_phien = request.args.get('loai_phien', 'all')
    page = max(1, request.args.get('page', 1, type=int))
    per_page = 10
    offset = (page - 1) * per_page

    conn = get_db_connection()
    cur = conn.cursor()
    try:
        where_clause = "WHERE tg_me.ma_nguoi_dung = %s"
        params = [session['ma_nguoi_dung']]

        if loai_phien in ('Ghép cặp', 'Gọi bạn bè'):
            where_clause += " AND p.loai_phien = %s"
            params.append(loai_phien)

        # Đếm tổng số phiên để phân trang
        cur.execute(
            f"""
            SELECT COUNT(*) AS tong
            FROM tham_gia tg_me
            JOIN phien_luyen_tap p ON tg_me.ma_phien = p.ma_phien
            {where_clause}
            """,
            params
        )
        tong = cur.fetchone()['tong']
        tong_trang = max(1, (tong + per_page - 1) // per_page)

        # Lấy danh sách phiên + thông tin đối tác + chủ đề
        cur.execute(
            f"""
            SELECT p.ma_phien, p.loai_phien, p.thoi_diem_bat_dau,
                   p.thoi_diem_ket_noi, p.thoi_diem_ket_thuc,
                   p.ly_do_ket_thuc, p.trang_thai,
                   cd.ten_tieng_viet AS ten_chu_de,
                   nd.ma_nguoi_dung AS ma_doi_tac,
                   nd.ten_hien_thi AS ten_doi_tac,
                   nd.ma_trinh_do AS trinh_do_doi_tac
            FROM tham_gia tg_me
            JOIN phien_luyen_tap p ON tg_me.ma_phien = p.ma_phien
            LEFT JOIN tham_gia tg_other
                   ON tg_other.ma_phien = p.ma_phien
                  AND tg_other.ma_nguoi_dung != tg_me.ma_nguoi_dung
            LEFT JOIN nguoi_dung nd ON tg_other.ma_nguoi_dung = nd.ma_nguoi_dung
            LEFT JOIN chu_de cd ON p.ma_chu_de = cd.ma_chu_de
            {where_clause}
            ORDER BY p.thoi_diem_bat_dau DESC
            LIMIT %s OFFSET %s
            """,
            params + [per_page, offset]
        )
        rows = cur.fetchall()

        now = datetime.now()
        ds_phien = []
        for r in rows:
            item = dict(r)
            # Tính thời lượng (chỉ tính từ lúc kết nối đến lúc kết thúc)
            if r['thoi_diem_ket_noi'] and r['thoi_diem_ket_thuc']:
                giay = int((r['thoi_diem_ket_thuc'] - r['thoi_diem_ket_noi']).total_seconds())
                phut, giay_du = divmod(max(0, giay), 60)
                item['thoi_luong'] = f"{phut}p {giay_du}s"
            else:
                item['thoi_luong'] = "0p 0s"

            # Chỉ cho phép báo cáo trong vòng 72 giờ kể từ khi kết thúc phiên
            if r['thoi_diem_ket_thuc']:
                item['co_the_bao_cao'] = (now - r['thoi_diem_ket_thuc']) <= timedelta(hours=72)
            else:
                item['co_the_bao_cao'] = False

            ds_phien.append(item)

        return render_template(
            'account/history.html',
            ds_phien=ds_phien,
            loai_phien=loai_phien,
            page=page,
            tong_trang=tong_trang
        )
    except Exception as e:
        flash(f'Lỗi tải lịch sử luyện tập: {e}', 'danger')
        return redirect(url_for('account.profile'))
    finally:
        cur.close()
        conn.close()
# ============================================================================
# 6. ĐĂNG NHẬP / LIÊN KẾT / GỠ GOOGLE OAUTH2 (TK-01-03 & TK-03-05)
# ============================================================================
@account_bp.route('/google/login')
def google_login():
    import os
    from urllib.parse import urlencode

    client_id = os.getenv('GOOGLE_CLIENT_ID', '').strip()
    client_secret = os.getenv('GOOGLE_CLIENT_SECRET', '').strip()

    # Nếu chưa cấu hình Google Cloud thật -> Chuyển sang chế độ mô phỏng để test
    if not client_id or not client_secret:
        return render_template('account/google_complete.html', mode='mock_login')

    redirect_uri = url_for('account.google_callback', _external=True)
    params = urlencode({
        'client_id': client_id,
        'redirect_uri': redirect_uri,
        'response_type': 'code',
        'scope': 'openid email profile',
        'access_type': 'online',
        'prompt': 'select_account'
    })
    return redirect(f"https://accounts.google.com/o/oauth2/v2/auth?{params}")


@account_bp.route('/google/callback', methods=['GET', 'POST'])
def google_callback():
    import os, json
    from urllib.parse import urlencode
    from urllib.request import Request, urlopen

    # Xử lý kết quả từ chế độ mô phỏng (POST) hoặc Google thật (GET)
    if request.method == 'POST':
        google_sub = request.form.get('google_sub', '').strip()
        google_email = request.form.get('google_email', '').strip().lower()
        google_name = request.form.get('google_name', '').strip()
    else:
        code = request.args.get('code')
        if not code:
            flash('Đăng nhập Google bị hủy hoặc không hợp lệ.', 'warning')
            return redirect(url_for('account.login'))

        client_id = os.getenv('GOOGLE_CLIENT_ID', '').strip()
        client_secret = os.getenv('GOOGLE_CLIENT_SECRET', '').strip()
        redirect_uri = url_for('account.google_callback', _external=True)

        try:
            # Đổi code lấy access_token
            token_req = Request(
                'https://oauth2.googleapis.com/token',
                data=urlencode({
                    'code': code,
                    'client_id': client_id,
                    'client_secret': client_secret,
                    'redirect_uri': redirect_uri,
                    'grant_type': 'authorization_code'
                }).encode('utf-8'),
                headers={'Content-Type': 'application/x-www-form-urlencoded'}
            )
            with urlopen(token_req, timeout=10) as resp:
                access_token = json.loads(resp.read().decode('utf-8')).get('access_token')

            # Lấy thông tin user từ Google
            user_req = Request(
                'https://www.googleapis.com/oauth2/v3/userinfo',
                headers={'Authorization': f'Bearer {access_token}'}
            )
            with urlopen(user_req, timeout=10) as resp:
                info = json.loads(resp.read().decode('utf-8'))

            google_sub = info.get('sub')
            google_email = info.get('email', '').lower()
            google_name = info.get('name', '')
        except Exception as e:
            flash(f'Lỗi xác thực Google: {e}', 'danger')
            return redirect(url_for('account.login'))

    if not google_sub or not google_email:
        flash('Không lấy được thông tin tài khoản Google.', 'danger')
        return redirect(url_for('account.login'))

    conn = get_db_connection()
    cur = conn.cursor()
    try:
        # Trường hợp A: Đang đăng nhập sẵn -> Liên kết thêm Google vào tài khoản hiện tại (TK-03-05)
        if 'ma_nguoi_dung' in session:
            cur.execute(
                "SELECT ma_nguoi_dung FROM danh_tinh_ngoai WHERE nha_cung_cap = 'Google' AND ma_dinh_danh_google = %s",
                (google_sub,)
            )
            existing = cur.fetchone()
            if existing and existing['ma_nguoi_dung'] != session['ma_nguoi_dung']:
                flash('Tài khoản Google này đã được liên kết với một tài khoản Leatal khác.', 'danger')
                return redirect(url_for('account.profile'))

            cur.execute(
                """
                INSERT INTO danh_tinh_ngoai (nha_cung_cap, ma_dinh_danh_google, ma_nguoi_dung)
                VALUES ('Google', %s, %s)
                ON CONFLICT DO NOTHING
                """,
                (google_sub, session['ma_nguoi_dung'])
            )
            conn.commit()
            flash(f'Đã liên kết thành công với Google ({google_email})!', 'success')
            return redirect(url_for('account.profile'))

        # Trường hợp B: Chưa đăng nhập -> Kiểm tra đã liên kết trong danh_tinh_ngoai chưa
        cur.execute(
            """
            SELECT nd.* FROM danh_tinh_ngoai dt
            JOIN nguoi_dung nd ON dt.ma_nguoi_dung = nd.ma_nguoi_dung
            WHERE dt.nha_cung_cap = 'Google' AND dt.ma_dinh_danh_google = %s
            """,
            (google_sub,)
        )
        user = cur.fetchone()

        if user:
            # Đăng nhập thẳng (thu hồi phiên cũ để đảm bảo 1 phiên hoạt động)
            import hashlib, secrets
            cur.execute(
                "UPDATE phien_dang_nhap SET thoi_diem_thu_hoi = CURRENT_TIMESTAMP WHERE ma_nguoi_dung = %s AND thoi_diem_thu_hoi IS NULL",
                (user['ma_nguoi_dung'],)
            )
            token_hash = hashlib.sha256(secrets.token_bytes(32)).hexdigest()
            fp_hash = hashlib.sha256((request.headers.get('User-Agent', '') + (request.remote_addr or '')).encode()).hexdigest()
            loai_phien = 'Đầy đủ' if user['trang_thai_tai_khoan'] == 'Hoạt động' else 'Hạn chế'

            cur.execute(
                """
                INSERT INTO phien_dang_nhap (ma_nguoi_dung, ma_bam_ma_lam_moi, loai_phien, dau_van_tay_thiet_bi, dia_chi_ip, trinh_duyet, het_han)
                VALUES (%s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP + INTERVAL '7 days')
                RETURNING ma_phien_dang_nhap
                """,
                (user['ma_nguoi_dung'], token_hash, loai_phien, fp_hash,
                 request.remote_addr or '127.0.0.1', request.headers.get('User-Agent', '')[:150])
            )
            ma_phien = cur.fetchone()['ma_phien_dang_nhap']
            conn.commit()

            session['ma_nguoi_dung'] = user['ma_nguoi_dung']
            session['email'] = user['email']
            session['ten_hien_thi'] = user['ten_hien_thi'] or user['email']
            session['loai_phien'] = loai_phien
            session['ma_phien_dang_nhap'] = ma_phien

            if user['trang_thai_tai_khoan'] == 'Chờ xóa':
                flash('Tài khoản đang ở trạng thái Chờ xóa. Bạn có thể khôi phục ngay bên dưới.', 'warning')
                return redirect(url_for('account.delete_account'))

            flash('Đăng nhập bằng Google thành công!', 'success')
            return redirect(url_for('account.profile'))

        # Trường hợp C: Chưa liên kết -> Lưu tạm vào session
        session['google_pending'] = {
            'sub': google_sub,
            'email': google_email,
            'name': google_name[:30] if google_name else ''
        }

        # Kiểm tra xem email có trùng tài khoản đã tồn tại không (KHÔNG tự động gộp!)
        cur.execute("SELECT ma_nguoi_dung, trang_thai_tai_khoan FROM nguoi_dung WHERE email_chuan_hoa = %s", (google_email,))
        existing_user = cur.fetchone()
        if existing_user:
            return render_template('account/google_complete.html', mode='verify_link', email=google_email)

        # Tài khoản hoàn toàn mới -> Yêu cầu nhập ngày sinh (18+) & đồng ý Điều khoản
        return render_template('account/google_complete.html', mode='register_new', email=google_email, name=google_name)
    finally:
        cur.close()
        conn.close()


@account_bp.route('/google/complete', methods=['POST'])
def google_complete():
    import hashlib, secrets
    pending = session.get('google_pending')
    if not pending:
        flash('Phiên xác thực Google đã hết hạn. Vui lòng thử lại.', 'warning')
        return redirect(url_for('account.login'))

    mode = request.form.get('mode')
    conn = get_db_connection()
    cur = conn.cursor()
    try:
        # 1. Xác thực chủ tài khoản cũ bằng mật khẩu trước khi liên kết Google
        if mode == 'verify_link':
            mat_khau = request.form.get('mat_khau', '')
            cur.execute("SELECT * FROM nguoi_dung WHERE email_chuan_hoa = %s", (pending['email'],))
            user = cur.fetchone()
            if not user or not user['mat_khau_da_bam'] or not check_password_hash(user['mat_khau_da_bam'], mat_khau):
                flash('Mật khẩu tài khoản cũ không chính xác.', 'danger')
                return render_template('account/google_complete.html', mode='verify_link', email=pending['email'])

            cur.execute(
                "INSERT INTO danh_tinh_ngoai (nha_cung_cap, ma_dinh_danh_google, ma_nguoi_dung) VALUES ('Google', %s, %s)",
                (pending['sub'], user['ma_nguoi_dung'])
            )
            user_id = user['ma_nguoi_dung']
            ten_ht = user['ten_hien_thi'] or user['email']

        # 2. Đăng ký mới bằng Google (bắt buộc đủ 18 tuổi & đồng ý điều khoản)
        elif mode == 'register_new':
            ngay_sinh_str = request.form.get('ngay_sinh', '')
            dong_y = request.form.get('dong_y') == 'on'

            if not ngay_sinh_str or not dong_y:
                flash('Vui lòng nhập ngày sinh và đồng ý với Điều khoản sử dụng.', 'danger')
                return render_template('account/google_complete.html', mode='register_new', email=pending['email'], name=pending['name'])

            ngay_sinh = datetime.strptime(ngay_sinh_str, '%Y-%m-%d').date()
            today = datetime.today().date()
            tuoi = today.year - ngay_sinh.year - ((today.month, today.day) < (ngay_sinh.month, ngay_sinh.day))
            if tuoi < 18:
                flash('Bạn phải từ đủ 18 tuổi trở lên mới được đăng ký Leatal.', 'danger')
                return render_template('account/google_complete.html', mode='register_new', email=pending['email'], name=pending['name'])

            cur.execute(
                """
                INSERT INTO nguoi_dung (email, email_chuan_hoa, ten_hien_thi, ngay_sinh, trang_thai_tai_khoan)
                VALUES (%s, %s, %s, %s, 'Hoạt động')
                RETURNING ma_nguoi_dung
                """,
                (pending['email'], pending['email'], pending['name'] or None, ngay_sinh)
            )
            user_id = cur.fetchone()['ma_nguoi_dung']
            ten_ht = pending['name'] or pending['email']

            cur.execute(
                "INSERT INTO danh_tinh_ngoai (nha_cung_cap, ma_dinh_danh_google, ma_nguoi_dung) VALUES ('Google', %s, %s)",
                (pending['sub'], user_id)
            )
            cur.execute("INSERT INTO cai_dat_rieng_tu (ma_nguoi_dung) VALUES (%s) ON CONFLICT DO NOTHING", (user_id,))

        else:
            return redirect(url_for('account.login'))

        # Tạo phiên đăng nhập mới
        token_hash = hashlib.sha256(secrets.token_bytes(32)).hexdigest()
        fp_hash = hashlib.sha256((request.headers.get('User-Agent', '') + (request.remote_addr or '')).encode()).hexdigest()
        cur.execute(
            """
            INSERT INTO phien_dang_nhap (ma_nguoi_dung, ma_bam_ma_lam_moi, loai_phien, dau_van_tay_thiet_bi, dia_chi_ip, trinh_duyet, het_han)
            VALUES (%s, %s, 'Đầy đủ', %s, %s, %s, CURRENT_TIMESTAMP + INTERVAL '7 days')
            RETURNING ma_phien_dang_nhap
            """,
            (user_id, token_hash, fp_hash, request.remote_addr or '127.0.0.1', request.headers.get('User-Agent', '')[:150])
        )
        ma_phien = cur.fetchone()['ma_phien_dang_nhap']
        conn.commit()

        session.pop('google_pending', None)
        session['ma_nguoi_dung'] = user_id
        session['email'] = pending['email']
        session['ten_hien_thi'] = ten_ht
        session['loai_phien'] = 'Đầy đủ'
        session['ma_phien_dang_nhap'] = ma_phien

        flash('Xác thực & liên kết tài khoản Google thành công!', 'success')
        return redirect(url_for('account.profile'))
    except Exception as e:
        conn.rollback()
        flash(f'Lỗi hệ thống: {e}', 'danger')
        return redirect(url_for('account.login'))
    finally:
        cur.close()
        conn.close()


@account_bp.route('/google/unlink', methods=['POST'])
def google_unlink():
    if 'ma_nguoi_dung' not in session:
        return redirect(url_for('account.login'))

    conn = get_db_connection()
    cur = conn.cursor()
    try:
        # Chỉ cho phép gỡ Google nếu tài khoản đã có mật khẩu (ràng buộc TK-03-05)
        cur.execute("SELECT mat_khau_da_bam FROM nguoi_dung WHERE ma_nguoi_dung = %s", (session['ma_nguoi_dung'],))
        user = cur.fetchone()
        if not user or not user['mat_khau_da_bam']:
            flash('Bạn cần đặt mật khẩu trước khi gỡ liên kết Google để tránh mất quyền truy cập.', 'warning')
            return redirect(url_for('account.profile'))

        cur.execute(
            "DELETE FROM danh_tinh_ngoai WHERE ma_nguoi_dung = %s AND nha_cung_cap = 'Google'",
            (session['ma_nguoi_dung'],)
        )
        conn.commit()
        flash('Đã gỡ liên kết tài khoản Google.', 'info')
        return redirect(url_for('account.profile'))
    finally:
        cur.close()
        conn.close()
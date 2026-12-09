import re
import hashlib
import secrets
import random
from datetime import date, datetime, timedelta
from flask import render_template, request, redirect, url_for, flash, session
from werkzeug.security import generate_password_hash, check_password_hash
from core.database import get_db_connection
from . import account_bp
import os
from werkzeug.utils import secure_filename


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

        # 1. Kiểm tra dữ liệu đầu vào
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

        # 2. Kiểm tra đủ 18 tuổi
        try:
            ngay_sinh = datetime.strptime(ngay_sinh_str, '%Y-%m-%d').date()
        except ValueError:
            flash('Ngày sinh không hợp lệ.', 'danger')
            return render_template('account/register.html')

        if tinh_tuoi(ngay_sinh) < 18:
            flash('Bạn phải đủ 18 tuổi trở lên để đăng ký tài khoản Leatal.', 'warning')
            return render_template('account/register.html')

        # 3. Lưu vào PostgreSQL
        email_chuan_hoa = email.lower()
        mat_khau_da_bam = generate_password_hash(mat_khau)

        conn = get_db_connection()
        cur = conn.cursor()
        try:
            # Kiểm tra email đã tồn tại chưa
            cur.execute(
                "SELECT ma_nguoi_dung FROM nguoi_dung WHERE email_chuan_hoa = %s",
                (email_chuan_hoa,)
            )
            if cur.fetchone():
                flash('Email này đã được sử dụng. Vui lòng dùng email khác.', 'danger')
                return render_template('account/register.html')

            # Thêm người dùng mới
            cur.execute(
                """
                INSERT INTO nguoi_dung (email, email_chuan_hoa, mat_khau_da_bam, ten_hien_thi, ngay_sinh)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING ma_nguoi_dung
                """,
                (email, email_chuan_hoa, mat_khau_da_bam, ten_hien_thi, ngay_sinh)
            )
            ma_nguoi_dung = cur.fetchone()['ma_nguoi_dung']

            # Khởi tạo cài đặt riêng tư mặc định
            cur.execute(
                "INSERT INTO cai_dat_rieng_tu (ma_nguoi_dung) VALUES (%s)",
                (ma_nguoi_dung,)
            )

            conn.commit()
            flash('Đăng ký thành công! Tài khoản đang ở trạng thái Chờ xác minh.', 'success')
            return redirect(url_for('account.register'))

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

            # Tài khoản 'Hoạt động' được phiên Đầy đủ, còn lại (Chờ xác minh / Chờ xóa) là Hạn chế
            loai_phien = 'Đầy đủ' if user['trang_thai_tai_khoan'] == 'Hoạt động' else 'Hạn chế'

            # Tạo thông tin phiên đăng nhập theo đúng cấu trúc bảng phien_dang_nhap
            ma_bam_ma_lam_moi = secrets.token_hex(32)  # 64 ký tự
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

            # Lưu vào Flask session
            session['ma_nguoi_dung'] = user['ma_nguoi_dung']
            session['ten_hien_thi'] = user['ten_hien_thi']
            session['ma_phien_dang_nhap'] = ma_phien
            session['loai_phien'] = loai_phien

            flash(f"Chào mừng {user['ten_hien_thi']} đăng nhập thành công! (Phiên: {loai_phien})", 'success')
            return redirect(url_for('account.login'))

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

    # Nếu chưa có mã OTP trong session hoặc người dùng bấm gửi lại mã
    if request.method == 'GET' and ('otp_code' not in session or request.args.get('resend') == '1'):
        otp = str(random.randint(100000, 999999))
        session['otp_code'] = otp
        print(f"=== [MOCK EMAIL] MA OTP XAC MINH CUA USER {session['ma_nguoi_dung']}: {otp} ===")
        flash(f'[Mô phỏng gửi Email] Mã OTP của bạn là: {otp}', 'info')

    if request.method == 'POST':
        otp_nhap = request.form.get('otp', '').strip()
        if otp_nhap != session.get('otp_code'):
            flash('Mã OTP không chính xác. Vui lòng thử lại.', 'danger')
            return render_template('account/verify_email.html')

        conn = get_db_connection()
        cur = conn.cursor()
        try:
            # 1. Cập nhật trạng thái tài khoản thành Hoạt động
            cur.execute(
                "UPDATE nguoi_dung SET trang_thai_tai_khoan = 'Hoạt động' WHERE ma_nguoi_dung = %s",
                (session['ma_nguoi_dung'],)
            )
            # 2. Nâng cấp phiên đăng nhập hiện tại thành Đầy đủ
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


ALLOWED_AVATAR_EXTS = {'jpg', 'jpeg', 'png', 'webp'}
MAX_AVATAR_SIZE = 5 * 1024 * 1024  # 5MB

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

                # Xử lý upload ảnh đại diện (TK-02-03)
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

                # Cập nhật bảng nguoi_dung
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

                # Cập nhật bảng quan_tam (TK-02-02)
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

        # Lấy thông tin người dùng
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

        # Tính nhóm tuổi từ ngày sinh (không lưu lặp trong bảng nguoi_dung)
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

        # Kiểm tra đủ hồ sơ bắt buộc để được ghép cặp (TK-02-01)
        ho_so_day_du = all([
            user['ten_hien_thi'], user['gioi_tinh'], user['ngay_sinh'],
            user['ma_trinh_do'], user['ma_muc_tieu']
        ])

        # Lấy danh mục trình độ, mục tiêu, chủ đề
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
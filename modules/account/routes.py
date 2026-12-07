import re
from datetime import date, datetime
from flask import render_template, request, redirect, url_for, flash
from werkzeug.security import generate_password_hash
from core.database import get_db_connection
from . import account_bp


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
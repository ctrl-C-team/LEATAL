import hashlib
import secrets
from functools import wraps
from flask import Blueprint, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
from core.database import get_db_connection

admin_bp = Blueprint('admin_rbac', __name__, url_prefix='/admin')


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'ma_quan_tri_vien' not in session:
            flash('Vui lòng đăng nhập cổng Quản trị.', 'warning')
            return redirect(url_for('admin_rbac.login'))
        return f(*args, **kwargs)
    return decorated


def super_admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'ma_quan_tri_vien' not in session:
            flash('Vui lòng đăng nhập cổng Quản trị.', 'warning')
            return redirect(url_for('admin_rbac.login'))
        if not session.get('la_super_admin'):
            flash('Chức năng này chỉ dành cho Super Admin.', 'danger')
            return redirect(url_for('admin_rbac.dashboard'))
        return f(*args, **kwargs)
    return decorated


def log_config(cur, admin_id, loai_doi_tuong, ma_doi_tuong, gia_tri_cu, gia_tri_moi):
    cur.execute(
        """
        INSERT INTO nhat_ky_cau_hinh (ma_quan_tri_vien, loai_doi_tuong, ma_doi_tuong, gia_tri_cu, gia_tri_moi)
        VALUES (%s, %s, %s, %s, %s)
        """,
        (admin_id, loai_doi_tuong, str(ma_doi_tuong), str(gia_tri_cu) if gia_tri_cu is not None else None,
         str(gia_tri_moi) if gia_tri_moi is not None else None)
    )


# ============================================================================
# PQ-00-01: ĐĂNG NHẬP, KÍCH HOẠT, ĐỔI MẬT KHẨU & ĐĂNG XUẤT ADMIN
# ============================================================================
@admin_bp.route('/login', methods=['GET', 'POST'])
def login():
    if 'ma_quan_tri_vien' in session:
        return redirect(url_for('admin_rbac.dashboard'))

    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        mat_khau = request.form.get('mat_khau', '')

        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute("SELECT * FROM quan_tri_vien WHERE LOWER(email) = %s", (email,))
            admin = cur.fetchone()
            if not admin:
                flash('Email quản trị không tồn tại.', 'danger')
                return render_template('admin/login.html')

            if admin['trang_thai'] == 'Khóa':
                flash('Tài khoản quản trị này đã bị khóa.', 'danger')
                return render_template('admin/login.html')

            if admin['trang_thai'] == 'Chờ kích hoạt':
                flash('Tài khoản chưa kích hoạt. Vui lòng kích hoạt & đặt mật khẩu trước.', 'warning')
                return redirect(url_for('admin_rbac.activate', email=admin['email']))

            if not admin['mat_khau_da_bam'] or not check_password_hash(admin['mat_khau_da_bam'], mat_khau):
                flash('Mật khẩu không chính xác.', 'danger')
                return render_template('admin/login.html')

            # Tạo phiên quản trị
            token_hash = hashlib.sha256(secrets.token_bytes(32)).hexdigest()
            cur.execute(
                """
                INSERT INTO phien_quan_tri (ma_quan_tri_vien, ma_bam_phien, dia_chi_ip)
                VALUES (%s, %s, %s)
                RETURNING ma_phien_quan_tri
                """,
                (admin['ma_quan_tri_vien'], token_hash, request.remote_addr or '127.0.0.1')
            )
            ma_phien = cur.fetchone()['ma_phien_quan_tri']

            # Lấy danh sách phân hệ được phân công
            cur.execute(
                """
                SELECT ma_phan_he FROM phan_cong
                WHERE ma_quan_tri_vien = %s AND ngay_thu_hoi IS NULL
                """,
                (admin['ma_quan_tri_vien'],)
            )
            phan_he = [r['ma_phan_he'] for r in cur.fetchall()]
            conn.commit()

            session['ma_quan_tri_vien'] = admin['ma_quan_tri_vien']
            session['admin_ten'] = admin['ten_hien_thi']
            session['admin_email'] = admin['email']
            session['la_super_admin'] = admin['la_super_admin']
            session['admin_phan_he'] = phan_he
            session['ma_phien_quan_tri'] = ma_phien

            flash(f"Chào mừng {admin['ten_hien_thi']} đến với Cổng Quản trị!", 'success')
            return redirect(url_for('admin_rbac.dashboard'))
        finally:
            cur.close()
            conn.close()

    return render_template('admin/login.html')


@admin_bp.route('/activate', methods=['GET', 'POST'])
def activate():
    email_prefill = request.args.get('email', '')
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        mat_khau = request.form.get('mat_khau', '')
        xac_nhan = request.form.get('xac_nhan', '')

        if len(mat_khau) < 6 or mat_khau != xac_nhan:
            flash('Mật khẩu phải từ 6 ký tự và khớp nhau.', 'danger')
            return render_template('admin/activate.html', email=email)

        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute("SELECT ma_quan_tri_vien, trang_thai FROM quan_tri_vien WHERE LOWER(email) = %s", (email,))
            admin = cur.fetchone()
            if not admin or admin['trang_thai'] != 'Chờ kích hoạt':
                flash('Tài khoản không tồn tại hoặc đã được kích hoạt trước đó.', 'danger')
                return render_template('admin/activate.html', email=email)

            cur.execute(
                """
                UPDATE quan_tri_vien
                SET mat_khau_da_bam = %s, trang_thai = 'Hoạt động'
                WHERE ma_quan_tri_vien = %s
                """,
                (generate_password_hash(mat_khau), admin['ma_quan_tri_vien'])
            )
            conn.commit()
            flash('Kích hoạt tài khoản Admin thành công! Hãy đăng nhập.', 'success')
            return redirect(url_for('admin_rbac.login'))
        finally:
            cur.close()
            conn.close()

    return render_template('admin/activate.html', email=email_prefill)


@admin_bp.route('/logout')
@admin_required
def logout():
    ma_phien = session.get('ma_phien_quan_tri')
    if ma_phien:
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute("UPDATE phien_quan_tri SET thoi_diem_thu_hoi = CURRENT_TIMESTAMP WHERE ma_phien_quan_tri = %s", (ma_phien,))
            conn.commit()
        finally:
            cur.close()
            conn.close()

    for key in ['ma_quan_tri_vien', 'admin_ten', 'admin_email', 'la_super_admin', 'admin_phan_he', 'ma_phien_quan_tri']:
        session.pop(key, None)
    flash('Đã đăng xuất cổng Quản trị.', 'info')
    return redirect(url_for('admin_rbac.login'))


@admin_bp.route('/change-password', methods=['GET', 'POST'])
@admin_required
def change_password():
    if request.method == 'POST':
        mk_cu = request.form.get('mk_cu', '')
        mk_moi = request.form.get('mk_moi', '')
        xac_nhan = request.form.get('xac_nhan', '')

        if len(mk_moi) < 6 or mk_moi != xac_nhan:
            flash('Mật khẩu mới phải từ 6 ký tự và khớp nhau.', 'danger')
            return render_template('admin/change_password.html')

        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute("SELECT mat_khau_da_bam FROM quan_tri_vien WHERE ma_quan_tri_vien = %s", (session['ma_quan_tri_vien'],))
            admin = cur.fetchone()
            if not admin or not check_password_hash(admin['mat_khau_da_bam'], mk_cu):
                flash('Mật khẩu hiện tại không đúng.', 'danger')
                return render_template('admin/change_password.html')

            cur.execute(
                "UPDATE quan_tri_vien SET mat_khau_da_bam = %s WHERE ma_quan_tri_vien = %s",
                (generate_password_hash(mk_moi), session['ma_quan_tri_vien'])
            )
            conn.commit()
            flash('Đổi mật khẩu Admin thành công!', 'success')
            return redirect(url_for('admin_rbac.dashboard'))
        finally:
            cur.close()
            conn.close()

    return render_template('admin/change_password.html')


@admin_bp.route('/')
@admin_bp.route('/dashboard')
@admin_required
def dashboard():
    conn = get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute("SELECT COUNT(*) AS c FROM nguoi_dung")
        tong_user = cur.fetchone()['c']
        cur.execute("SELECT COUNT(*) AS c FROM quan_tri_vien")
        tong_admin = cur.fetchone()['c']
        cur.execute("SELECT COUNT(*) AS c FROM chu_de WHERE trang_thai = 'Hiện'")
        tong_chu_de = cur.fetchone()['c']
        cur.execute("SELECT COUNT(*) AS c FROM tham_so")
        tong_tham_so = cur.fetchone()['c']
        return render_template('admin/dashboard.html', tong_user=tong_user, tong_admin=tong_admin,
                               tong_chu_de=tong_chu_de, tong_tham_so=tong_tham_so)
    finally:
        cur.close()
        conn.close()


# ============================================================================
# PQ-01-01, PQ-01-02, PQ-02-01: QUẢN LÝ ADMIN & PHÂN QUYỀN
# ============================================================================
@admin_bp.route('/admins', methods=['GET', 'POST'])
@super_admin_required
def manage_admins():
    conn = get_db_connection()
    cur = conn.cursor()
    try:
        if request.method == 'POST':
            action = request.form.get('action')

            # Tạo mới Admin (PQ-01-02)
            if action == 'create':
                email = request.form.get('email', '').strip().lower()
                ten = request.form.get('ten_hien_thi', '').strip()
                la_sa = request.form.get('la_super_admin') == 'on'

                if not email or not ten:
                    flash('Vui lòng nhập đầy đủ Email và Tên hiển thị.', 'danger')
                else:
                    cur.execute(
                        """
                        INSERT INTO quan_tri_vien (email, ten_hien_thi, la_super_admin, trang_thai)
                        VALUES (%s, %s, %s, 'Chờ kích hoạt')
                        RETURNING ma_quan_tri_vien
                        """,
                        (email, ten, la_sa)
                    )
                    new_id = cur.fetchone()['ma_quan_tri_vien']
                    cur.execute(
                        """
                        INSERT INTO nhat_ky_phan_quyen (ma_quan_tri_vien_thuc_hien, ma_quan_tri_vien_dich, loai_thao_tac)
                        VALUES (%s, %s, 'Tạo mới')
                        """,
                        (session['ma_quan_tri_vien'], new_id)
                    )
                    conn.commit()
                    flash(f'Đã tạo Admin {ten} ({email}). Hãy dùng trang Kích hoạt (/admin/activate) để đặt mật khẩu.', 'success')

            # Khóa / Mở khóa Admin (PQ-01-02)
            elif action == 'toggle_lock':
                target_id = int(request.form.get('ma_quan_tri_vien'))
                if target_id == session['ma_quan_tri_vien']:
                    flash('Không thể tự khóa tài khoản của chính mình.', 'danger')
                else:
                    cur.execute("SELECT trang_thai, la_super_admin FROM quan_tri_vien WHERE ma_quan_tri_vien = %s", (target_id,))
                    target = cur.fetchone()
                    if target:
                        if target['trang_thai'] != 'Khóa':
                            # Không khóa Super Admin cuối cùng
                            if target['la_super_admin']:
                                cur.execute("SELECT COUNT(*) AS c FROM quan_tri_vien WHERE la_super_admin = TRUE AND trang_thai = 'Hoạt động'")
                                if cur.fetchone()['c'] <= 1:
                                    flash('Không thể khóa Super Admin hoạt động cuối cùng.', 'danger')
                                    return redirect(url_for('admin_rbac.manage_admins'))
                            cur.execute("UPDATE quan_tri_vien SET trang_thai = 'Khóa' WHERE ma_quan_tri_vien = %s", (target_id,))
                            cur.execute("UPDATE phien_quan_tri SET thoi_diem_thu_hoi = CURRENT_TIMESTAMP WHERE ma_quan_tri_vien = %s AND thoi_diem_thu_hoi IS NULL", (target_id,))
                            loai_tt = 'Khóa'
                        else:
                            cur.execute("UPDATE quan_tri_vien SET trang_thai = 'Hoạt động' WHERE ma_quan_tri_vien = %s", (target_id,))
                            loai_tt = 'Mở khóa'

                        cur.execute(
                            """
                            INSERT INTO nhat_ky_phan_quyen (ma_quan_tri_vien_thuc_hien, ma_quan_tri_vien_dich, loai_thao_tac)
                            VALUES (%s, %s, %s)
                            """,
                            (session['ma_quan_tri_vien'], target_id, loai_tt)
                        )
                        conn.commit()
                        flash(f'Đã {loai_tt} tài khoản quản trị.', 'success')

            # Cập nhật phân công phân hệ (PQ-02-01)
            elif action == 'update_roles':
                target_id = int(request.form.get('ma_quan_tri_vien'))
                selected_mods = set(request.form.getlist('phan_he'))

                cur.execute("SELECT ma_phan_he FROM phan_cong WHERE ma_quan_tri_vien = %s AND ngay_thu_hoi IS NULL", (target_id,))
                current_mods = {r['ma_phan_he'] for r in cur.fetchall()}

                # Cấp mới
                for mod in (selected_mods - current_mods):
                    cur.execute(
                        "INSERT INTO phan_cong (ma_quan_tri_vien, ma_phan_he, ma_quan_tri_vien_phan_cong) VALUES (%s, %s, %s)",
                        (target_id, mod, session['ma_quan_tri_vien'])
                    )
                    cur.execute(
                        "INSERT INTO nhat_ky_phan_quyen (ma_quan_tri_vien_thuc_hien, ma_quan_tri_vien_dich, loai_thao_tac, ma_phan_he) VALUES (%s, %s, 'Cấp quyền', %s)",
                        (session['ma_quan_tri_vien'], target_id, mod)
                    )
                # Thu hồi
                for mod in (current_mods - selected_mods):
                    cur.execute(
                        "UPDATE phan_cong SET ngay_thu_hoi = CURRENT_TIMESTAMP WHERE ma_quan_tri_vien = %s AND ma_phan_he = %s AND ngay_thu_hoi IS NULL",
                        (target_id, mod)
                    )
                    cur.execute(
                        "INSERT INTO nhat_ky_phan_quyen (ma_quan_tri_vien_thuc_hien, ma_quan_tri_vien_dich, loai_thao_tac, ma_phan_he) VALUES (%s, %s, 'Thu hồi', %s)",
                        (session['ma_quan_tri_vien'], target_id, mod)
                    )
                conn.commit()
                flash('Đã cập nhật phân quyền thành công!', 'success')

            return redirect(url_for('admin_rbac.manage_admins'))

        # GET: Danh sách Admin & Phân hệ (PQ-01-01)
        q = request.args.get('q', '').strip()
        if q:
            cur.execute(
                "SELECT * FROM quan_tri_vien WHERE ten_hien_thi ILIKE %s OR email ILIKE %s ORDER BY ma_quan_tri_vien",
                (f'%{q}%', f'%{q}%')
            )
        else:
            cur.execute("SELECT * FROM quan_tri_vien ORDER BY ma_quan_tri_vien")
        ds_admin = cur.fetchall()

        cur.execute("SELECT * FROM phan_he_quan_tri ORDER BY ma_phan_he")
        ds_phan_he = cur.fetchall()

        cur.execute("SELECT ma_quan_tri_vien, ma_phan_he FROM phan_cong WHERE ngay_thu_hoi IS NULL")
        quyen_map = {}
        for r in cur.fetchall():
            quyen_map.setdefault(r['ma_quan_tri_vien'], []).append(r['ma_phan_he'])

        return render_template('admin/admins.html', ds_admin=ds_admin, ds_phan_he=ds_phan_he, quyen_map=quyen_map, q=q)
    except Exception as e:
        conn.rollback()
        flash(f'Lỗi: {e}', 'danger')
        return redirect(url_for('admin_rbac.dashboard'))
    finally:
        cur.close()
        conn.close()


# ============================================================================
# PQ-03-01 & PQ-03-02: TRA CỨU NHẬT KÝ (AUDIT LOGS)
# ============================================================================
@admin_bp.route('/audit-logs')
@super_admin_required
def audit_logs():
    tab = request.args.get('tab', 'rbac')
    conn = get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT nk.*, q1.ten_hien_thi AS ten_thuc_hien, q2.ten_hien_thi AS ten_dich
            FROM nhat_ky_phan_quyen nk
            JOIN quan_tri_vien q1 ON nk.ma_quan_tri_vien_thuc_hien = q1.ma_quan_tri_vien
            JOIN quan_tri_vien q2 ON nk.ma_quan_tri_vien_dich = q2.ma_quan_tri_vien
            ORDER BY nk.ngay_thuc_hien DESC LIMIT 50
            """
        )
        nk_phan_quyen = cur.fetchall()

        cur.execute(
            """
            SELECT nk.*, q.ten_hien_thi
            FROM nhat_ky_truy_cap nk
            JOIN quan_tri_vien q ON nk.ma_quan_tri_vien = q.ma_quan_tri_vien
            ORDER BY nk.thoi_diem DESC LIMIT 50
            """
        )
        nk_truy_cap = cur.fetchall()

        cur.execute(
            """
            SELECT nk.*, q.ten_hien_thi
            FROM nhat_ky_cau_hinh nk
            JOIN quan_tri_vien q ON nk.ma_quan_tri_vien = q.ma_quan_tri_vien
            ORDER BY nk.thoi_diem DESC LIMIT 50
            """
        )
        nk_cau_hinh = cur.fetchall()

        return render_template('admin/audit_logs.html', tab=tab,
                               nk_phan_quyen=nk_phan_quyen, nk_truy_cap=nk_truy_cap, nk_cau_hinh=nk_cau_hinh)
    finally:
        cur.close()
        conn.close()


# ============================================================================
# PQ-04-01 & PQ-04-02: QUẢN LÝ DANH MỤC (CHỦ ĐỀ, CÂU HỎI, LÝ DO BC, TỪ KHÓA CẤM)
# ============================================================================
@admin_bp.route('/catalogs', methods=['GET', 'POST'])
@super_admin_required
def catalogs():
    conn = get_db_connection()
    cur = conn.cursor()
    try:
        if request.method == 'POST':
            action = request.form.get('action')

            if action == 'add_topic':
                ma = request.form.get('ma_chu_de', '').strip().upper()
                ten_en = request.form.get('ten_tieng_anh', '').strip()
                ten_vi = request.form.get('ten_tieng_viet', '').strip()
                tu = request.form.get('ma_trinh_do_tu', 'A1')
                den = request.form.get('ma_trinh_do_den', 'C2')
                cur.execute(
                    "INSERT INTO chu_de (ma_chu_de, ten_tieng_anh, ten_tieng_viet, ma_trinh_do_tu, ma_trinh_do_den) VALUES (%s, %s, %s, %s, %s)",
                    (ma, ten_en, ten_vi, tu, den)
                )
                log_config(cur, session['ma_quan_tri_vien'], 'Chủ đề', ma, None, f'{ten_vi} ({tu}-{den})')
                conn.commit()
                flash('Đã thêm chủ đề mới!', 'success')

            elif action == 'toggle_topic':
                ma = request.form.get('ma_chu_de')
                cur.execute("SELECT trang_thai FROM chu_de WHERE ma_chu_de = %s", (ma,))
                cu = cur.fetchone()['trang_thai']
                moi = 'Ẩn' if cu == 'Hiện' else 'Hiện'
                cur.execute("UPDATE chu_de SET trang_thai = %s WHERE ma_chu_de = %s", (moi, ma))
                log_config(cur, session['ma_quan_tri_vien'], 'Chủ đề', ma, cu, moi)
                conn.commit()
                flash(f'Đã chuyển chủ đề {ma} sang trạng thái {moi}.', 'info')

            elif action == 'add_icebreaker':
                ma_cd = request.form.get('ma_chu_de')
                noi_dung = request.form.get('noi_dung', '').strip()
                cur.execute("SELECT COALESCE(MAX(thu_tu), 0) + 1 AS tt FROM cau_hoi_mo_dau WHERE ma_chu_de = %s", (ma_cd,))
                tt = cur.fetchone()['tt']
                cur.execute("INSERT INTO cau_hoi_mo_dau (ma_chu_de, noi_dung, thu_tu) VALUES (%s, %s, %s)", (ma_cd, noi_dung, tt))
                log_config(cur, session['ma_quan_tri_vien'], 'Câu hỏi mở đầu', ma_cd, None, noi_dung)
                conn.commit()
                flash('Đã thêm câu hỏi mở đầu!', 'success')

            elif action == 'add_reason':
                ma = request.form.get('ma_ly_do', '').strip().upper()
                ten = request.form.get('ten_ly_do', '').strip()
                muc_do = request.form.get('muc_do', 'Nhẹ')
                cur.execute("INSERT INTO ly_do_bao_cao (ma_ly_do, ten_ly_do, muc_do) VALUES (%s, %s, %s)", (ma, ten, muc_do))
                log_config(cur, session['ma_quan_tri_vien'], 'Lý do báo cáo', ma, None, f'{ten} ({muc_do})')
                conn.commit()
                flash('Đã thêm lý do báo cáo!', 'success')

            elif action == 'add_keyword':
                tk = request.form.get('tu_khoa', '').strip().lower()
                if tk:
                    cur.execute("INSERT INTO tu_khoa_cam (tu_khoa) VALUES (%s) ON CONFLICT DO NOTHING", (tk,))
                    log_config(cur, session['ma_quan_tri_vien'], 'Từ khóa cấm', tk, None, 'Hiện')
                    conn.commit()
                    flash('Đã thêm từ khóa cấm!', 'success')

            return redirect(url_for('admin_rbac.catalogs'))

        cur.execute("SELECT * FROM chu_de ORDER BY ma_chu_de")
        ds_chu_de = cur.fetchall()
        cur.execute("SELECT * FROM trinh_do ORDER BY thu_tu")
        ds_trinh_do = cur.fetchall()
        cur.execute("SELECT c.*, cd.ten_tieng_viet FROM cau_hoi_mo_dau c JOIN chu_de cd ON c.ma_chu_de = cd.ma_chu_de ORDER BY c.ma_chu_de, c.thu_tu")
        ds_cau_hoi = cur.fetchall()
        cur.execute("SELECT * FROM ly_do_bao_cao ORDER BY ma_ly_do")
        ds_ly_do = cur.fetchall()
        cur.execute("SELECT * FROM tu_khoa_cam ORDER BY ma_tu_khoa DESC")
        ds_tu_khoa = cur.fetchall()

        return render_template('admin/catalogs.html', ds_chu_de=ds_chu_de, ds_trinh_do=ds_trinh_do,
                               ds_cau_hoi=ds_cau_hoi, ds_ly_do=ds_ly_do, ds_tu_khoa=ds_tu_khoa)
    except Exception as e:
        conn.rollback()
        flash(f'Lỗi: {e}', 'danger')
        return redirect(url_for('admin_rbac.catalogs'))
    finally:
        cur.close()
        conn.close()


# ============================================================================
# PQ-04-03 & PQ-04-04: THAM SỐ HỆ THỐNG & PHIÊN BẢN ĐIỀU KHOẢN
# ============================================================================
@admin_bp.route('/settings', methods=['GET', 'POST'])
@super_admin_required
def system_settings():
    conn = get_db_connection()
    cur = conn.cursor()
    try:
        if request.method == 'POST':
            action = request.form.get('action')

            if action == 'update_param':
                ma = request.form.get('ma_tham_so')
                gia_tri_moi = request.form.get('gia_tri', '').strip()
                cur.execute("SELECT * FROM tham_so WHERE ma_tham_so = %s", (ma,))
                ts = cur.fetchone()
                if ts and ts['cho_phep_sua']:
                    cur.execute("UPDATE tham_so SET gia_tri = %s WHERE ma_tham_so = %s", (gia_tri_moi, ma))
                    log_config(cur, session['ma_quan_tri_vien'], 'Tham số', ma, ts['gia_tri'], gia_tri_moi)
                    conn.commit()
                    flash(f'Đã cập nhật tham số {ma} = {gia_tri_moi}.', 'success')
                else:
                    flash('Tham số này bị khóa, không được phép sửa.', 'warning')

            elif action == 'publish_terms':
                loai = request.form.get('loai_van_ban')
                phien_ban = request.form.get('phien_ban', '').strip()
                noi_dung = request.form.get('noi_dung', '').strip()
                if loai and phien_ban and noi_dung:
                    cur.execute(
                        "UPDATE dieu_khoan SET trang_thai = 'Hết hiệu lực' WHERE loai_van_ban = %s AND trang_thai = 'Hiệu lực'",
                        (loai,)
                    )
                    cur.execute(
                        """
                        INSERT INTO dieu_khoan (loai_van_ban, phien_ban, noi_dung, ngay_hieu_luc, trang_thai, ma_quan_tri_vien_tao)
                        VALUES (%s, %s, %s, CURRENT_TIMESTAMP, 'Hiệu lực', %s)
                        """,
                        (loai, phien_ban, noi_dung, session['ma_quan_tri_vien'])
                    )
                    log_config(cur, session['ma_quan_tri_vien'], 'Điều khoản', f'{loai} {phien_ban}', None, 'Hiệu lực')
                    conn.commit()
                    flash(f'Đã công bố {loai} phiên bản {phien_ban}!', 'success')

            return redirect(url_for('admin_rbac.system_settings'))

        cur.execute("SELECT * FROM tham_so ORDER BY ma_tham_so")
        ds_tham_so = cur.fetchall()
        cur.execute("SELECT * FROM dieu_khoan ORDER BY ngay_tao DESC")
        ds_dieu_khoan = cur.fetchall()
        return render_template('admin/settings.html', ds_tham_so=ds_tham_so, ds_dieu_khoan=ds_dieu_khoan)
    except Exception as e:
        conn.rollback()
        flash(f'Lỗi: {e}', 'danger')
        return redirect(url_for('admin_rbac.system_settings'))
    finally:
        cur.close()
        conn.close()
from flask import jsonify
from psycopg2.extras import RealDictCursor
from core.database import get_db_connection
from modules.moderation import get_current_admin_id
from modules.safety_support.services import push_notification

MODERATION_MODULE_CODE = "MOD-06"


def get_authorized_admin(
    admin_id: int,
    module_code: str = MODERATION_MODULE_CODE,
) -> tuple[dict | None, str | None, int]:
    """
    [MOD-06][KD-01-01..KD-07-01] Kiem tra quan tri vien ton tai, dang o trang thai 'Hoạt động',
    va la Super Admin hoac dang duoc phan cong vao phan he module_code (chua bi thu hoi).
    Tra ve (admin_dict, error_message, http_status).
    """
    conn = get_db_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT
                    ma_quan_tri_vien,
                    email,
                    ten_hien_thi,
                    la_super_admin,
                    trang_thai
                FROM quan_tri_vien
                WHERE ma_quan_tri_vien = %s;
                """,
                (admin_id,),
            )
            admin = cur.fetchone()
            if not admin:
                return None, "Tai khoan quan tri vien khong ton tai.", 401
            if admin["trang_thai"] != "Hoạt động":
                return None, "Tai khoan quan tri vien khong o trang thai hoat dong.", 403

            admin_dict = dict(admin)
            if admin_dict["la_super_admin"]:
                return admin_dict, None, 200

            cur.execute(
                """
                SELECT ma_phan_cong
                FROM phan_cong
                WHERE ma_quan_tri_vien = %s
                  AND ma_phan_he = %s
                  AND ngay_thu_hoi IS NULL
                LIMIT 1;
                """,
                (admin_id, module_code),
            )
            if not cur.fetchone():
                return (
                    None,
                    f"Ban khong co quyen truy cap phan he {module_code}.",
                    403,
                )

            return admin_dict, None, 200
    finally:
        conn.close()


def require_moderator(
    module_code: str = MODERATION_MODULE_CODE,
) -> tuple[dict | None, tuple | None]:
    """
    [MOD-06][KD-01-01..KD-07-01] Helper dung trong Controller: lay admin hien tai va xac thuc quyen MOD-06.
    Tra ve (admin_dict, None) neu hop le; nguoc lai tra ve (None, (response, status_code)).
    """
    admin_id = get_current_admin_id()
    if not admin_id:
        return None, (jsonify({"error": "Vui long dang nhap tai khoan quan tri."}), 401)

    admin, error_msg, status_code = get_authorized_admin(
        admin_id=admin_id,
        module_code=module_code,
    )
    if error_msg:
        return None, (jsonify({"error": error_msg}), status_code)

    return admin, None


def notify_user_safe(user_id: int, group_code: str, content: str) -> None:
    """[MOD-06][KD-01-01..KD-07-01] Gui thong bao cho nguoi dung, bo qua loi phu de khong gian doan nghiep vu kiem duyet."""
    try:
        push_notification(
            user_id=user_id,
            group_code=group_code,
            content=content,
        )
    except Exception:
        pass
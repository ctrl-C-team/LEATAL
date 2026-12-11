from psycopg2.extras import RealDictCursor
from core.database import get_db_connection


def is_blocked(user_a_id: int, user_b_id: int) -> bool:
    """
    [MOD-05][BV-02-01] Kiem tra 2 chieu xem user_a va user_b co dang chan nhau hay khong.
    Dung cho luong ghep cap (KN-02-03), nhan tin (KN-04-01) va goi ban be (TT-02-01).
    """
    if not user_a_id or not user_b_id or user_a_id == user_b_id:
        return False

    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT 1
                FROM chan
                WHERE ngay_bo_chan IS NULL
                  AND (
                      (ma_nguoi_chan = %s AND ma_nguoi_bi_chan = %s)
                      OR (ma_nguoi_chan = %s AND ma_nguoi_bi_chan = %s)
                  )
                LIMIT 1;
                """,
                (user_a_id, user_b_id, user_b_id, user_a_id),
            )
            return cur.fetchone() is not None
    finally:
        conn.close()


def get_active_sanction(user_id: int) -> dict | None:
    """
    [MOD-05][MOD-06][KD-04-01] Lay che tai co hieu luc cao nhat cua nguoi dung (Khoa vinh vien > Tam khoa > Han che ghep).
    Tra ve dict thong tin che tai hoac None neu tai khoan binh thuong.
    """
    if not user_id:
        return None

    conn = get_db_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT
                    s.ma_nhat_ky,
                    s.ma_bao_cao,
                    s.bien_phap,
                    s.ngay_het_han,
                    s.ly_do,
                    s.ngay_xu_ly
                FROM nhat_ky_kiem_duyet s
                WHERE s.ma_tai_khoan_bi_xu_ly = %s
                  AND s.bien_phap IN ('Khóa vĩnh viễn', 'Tạm khóa', 'Hạn chế ghép')
                  AND (s.ngay_het_han IS NULL OR s.ngay_het_han > CURRENT_TIMESTAMP)
                  AND NOT EXISTS (
                      SELECT 1
                      FROM nhat_ky_kiem_duyet r
                      WHERE r.ma_tai_khoan_bi_xu_ly = s.ma_tai_khoan_bi_xu_ly
                        AND (
                            (
                                r.ma_nhat_ky_lien_quan = s.ma_nhat_ky
                                AND r.bien_phap IN ('Mở khóa', 'Gỡ hạn chế', 'Gỡ chế tài')
                            )
                            OR (
                                r.ngay_xu_ly > s.ngay_xu_ly
                                AND (
                                    (s.bien_phap IN ('Khóa vĩnh viễn', 'Tạm khóa')
                                     AND r.bien_phap IN ('Mở khóa', 'Gỡ chế tài'))
                                    OR
                                    (s.bien_phap = 'Hạn chế ghép'
                                     AND r.bien_phap IN ('Gỡ hạn chế', 'Gỡ chế tài'))
                                )
                            )
                        )
                  )
                ORDER BY
                    CASE s.bien_phap
                        WHEN 'Khóa vĩnh viễn' THEN 1
                        WHEN 'Tạm khóa' THEN 2
                        WHEN 'Hạn chế ghép' THEN 3
                    END,
                    s.ngay_xu_ly DESC
                LIMIT 1;
                """,
                (user_id,),
            )
            row = cur.fetchone()
            return dict(row) if row else None
    finally:
        conn.close()


def push_notification(user_id: int, group_code: str, content: str) -> dict | None:
    """
    [MOD-05][BV-03-01] Gui thong bao cho nguoi dung.
    - Nhom bat_buoc = TRUE (vd: SECURITY) luon gui, khong phu thuoc cai dat nguoi dung.
    - Nhom khac (CALL, FRIEND, MESSAGE, REPORT) chi gui neu nguoi dung khong tat.
    """
    if not user_id or not group_code or not content:
        raise ValueError("Thieu user_id, group_code hoac content.")

    conn = get_db_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT ma_nhom_thong_bao, bat_buoc
                FROM nhom_thong_bao
                WHERE ma_nhom_thong_bao = %s;
                """,
                (group_code,),
            )
            group = cur.fetchone()
            if not group:
                raise ValueError(f"Nhom thong bao khong ton tai: {group_code}")

            if not group["bat_buoc"]:
                cur.execute(
                    """
                    SELECT bat
                    FROM cai_dat_thong_bao
                    WHERE ma_nguoi_dung = %s AND ma_nhom_thong_bao = %s;
                    """,
                    (user_id, group_code),
                )
                setting = cur.fetchone()
                if setting and setting["bat"] is False:
                    return None

            cur.execute(
                """
                INSERT INTO thong_bao (ma_nguoi_dung, ma_nhom_thong_bao, noi_dung)
                VALUES (%s, %s, %s)
                RETURNING ma_thong_bao, ma_nguoi_dung, ma_nhom_thong_bao, noi_dung, da_doc, ngay_tao;
                """,
                (user_id, group_code, content[:500]),
            )
            created = cur.fetchone()
        conn.commit()
        return dict(created)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
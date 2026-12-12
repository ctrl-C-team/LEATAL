from psycopg2.extras import RealDictCursor
from core.database import get_db_connection


class NotificationModel:
    """[MOD-05][BV-03-01] Xu ly CSDL cho BV-03-01: Thong bao & Cau hinh bat/tat nhom thong bao."""

    @staticmethod
    def get_notifications(
        user_id: int, unread_only: bool = False, limit: int = 50, offset: int = 0
    ) -> dict:
        """[MOD-05][BV-03-01] get_notifications."""
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                where_extra = "AND tb.da_doc = FALSE" if unread_only else ""
                cur.execute(
                    f"""
                    SELECT
                        tb.ma_thong_bao,
                        tb.ma_nhom_thong_bao,
                        ntb.ten_nhom,
                        ntb.bat_buoc,
                        tb.noi_dung,
                        tb.da_doc,
                        tb.ngay_tao
                    FROM thong_bao tb
                    JOIN nhom_thong_bao ntb
                      ON ntb.ma_nhom_thong_bao = tb.ma_nhom_thong_bao
                    WHERE tb.ma_nguoi_dung = %s
                    {where_extra}
                    ORDER BY tb.ngay_tao DESC
                    LIMIT %s OFFSET %s;
                    """,
                    (user_id, limit, offset),
                )
                items = [dict(row) for row in cur.fetchall()]

                cur.execute(
                    """
                    SELECT COUNT(*) AS unread_count
                    FROM thong_bao
                    WHERE ma_nguoi_dung = %s AND da_doc = FALSE;
                    """,
                    (user_id,),
                )
                unread_count = cur.fetchone()["unread_count"]

                return {"notifications": items, "unread_count": unread_count}
        finally:
            conn.close()

    @staticmethod
    def mark_as_read(user_id: int, notification_id: int | None = None) -> int:
        """[MOD-05][BV-03-01] Danh dau 1 thong bao hoac tat ca thong bao cua nguoi dung la da doc."""
        conn = get_db_connection()
        try:
            with conn.cursor() as cur:
                if notification_id is not None:
                    cur.execute(
                        """
                        UPDATE thong_bao
                        SET da_doc = TRUE
                        WHERE ma_nguoi_dung = %s
                          AND ma_thong_bao = %s
                          AND da_doc = FALSE;
                        """,
                        (user_id, notification_id),
                    )
                else:
                    cur.execute(
                        """
                        UPDATE thong_bao
                        SET da_doc = TRUE
                        WHERE ma_nguoi_dung = %s
                          AND da_doc = FALSE;
                        """,
                        (user_id,),
                    )
                updated_count = cur.rowcount
            conn.commit()
            return updated_count
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def delete_notification(user_id: int, notification_id: int) -> bool:
        """[MOD-05][BV-03-01] Xoa 1 thong bao thuoc ve nguoi dung."""
        conn = get_db_connection()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    DELETE FROM thong_bao
                    WHERE ma_thong_bao = %s AND ma_nguoi_dung = %s
                    RETURNING ma_thong_bao;
                    """,
                    (notification_id, user_id),
                )
                deleted = cur.fetchone() is not None
            conn.commit()
            return deleted
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def get_settings(user_id: int) -> list[dict]:
        """[MOD-05][BV-03-01] Lay cau hinh bat/tat cac nhom thong bao (nhom bat_buoc luon la True)."""
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        ntb.ma_nhom_thong_bao,
                        ntb.ten_nhom,
                        ntb.bat_buoc,
                        CASE
                            WHEN ntb.bat_buoc THEN TRUE
                            ELSE COALESCE(cd.bat, TRUE)
                        END AS bat
                    FROM nhom_thong_bao ntb
                    LEFT JOIN cai_dat_thong_bao cd
                      ON cd.ma_nhom_thong_bao = ntb.ma_nhom_thong_bao
                     AND cd.ma_nguoi_dung = %s
                    ORDER BY ntb.bat_buoc DESC, ntb.ma_nhom_thong_bao ASC;
                    """,
                    (user_id,),
                )
                return [dict(row) for row in cur.fetchall()]
        finally:
            conn.close()

    @staticmethod
    def update_setting(user_id: int, group_code: str, enabled: bool) -> dict:
        """[MOD-05][BV-03-01] Cap nhat bat/tat 1 nhom thong bao; cam tat nhom bat_buoc (vd: SECURITY)."""
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT ma_nhom_thong_bao, ten_nhom, bat_buoc
                    FROM nhom_thong_bao
                    WHERE ma_nhom_thong_bao = %s;
                    """,
                    (group_code,),
                )
                group = cur.fetchone()
                if not group:
                    raise ValueError(f"Nhom thong bao khong ton tai: {group_code}")
                if group["bat_buoc"] and not enabled:
                    raise ValueError("Khong the tat nhom thong bao bat buoc (An toan tai khoan).")

                cur.execute(
                    """
                    INSERT INTO cai_dat_thong_bao (ma_nguoi_dung, ma_nhom_thong_bao, bat)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (ma_nguoi_dung, ma_nhom_thong_bao)
                    DO UPDATE SET bat = EXCLUDED.bat
                    RETURNING ma_nguoi_dung, ma_nhom_thong_bao, bat;
                    """,
                    (user_id, group_code, enabled),
                )
                saved = dict(cur.fetchone())
            conn.commit()
            return saved
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
from psycopg2.extras import RealDictCursor
from core.database import get_db_connection


class BlockModel:
    """[MOD-05][BV-02-01] Xu ly CSDL cho BV-02-01: Chan nguoi dung & Quan ly bo chan."""

    @staticmethod
    def block_user(
        blocker_id: int, target_id: int, active_session_id: int | None = None
    ) -> dict:
        """[MOD-05][BV-02-01] block_user."""
        if not blocker_id or not target_id:
            raise ValueError("Thieu ma nguoi chan hoac nguoi bi chan.")
        if blocker_id == target_id:
            raise ValueError("Khong the tu chan chinh minh.")

        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                # 1. Kiem tra nguoi bi chan co ton tai khong
                cur.execute(
                    "SELECT ma_nguoi_dung FROM nguoi_dung WHERE ma_nguoi_dung = %s;",
                    (target_id,),
                )
                if not cur.fetchone():
                    raise ValueError("Nguoi dung can chan khong ton tai.")

                # 2. Kiem tra da chan truoc do chua
                cur.execute(
                    """
                    SELECT ma_chan, ngay_chan
                    FROM chan
                    WHERE ma_nguoi_chan = %s
                      AND ma_nguoi_bi_chan = %s
                      AND ngay_bo_chan IS NULL
                    LIMIT 1;
                    """,
                    (blocker_id, target_id),
                )
                existing = cur.fetchone()
                if existing:
                    block_record = dict(existing)
                    already_blocked = True
                else:
                    cur.execute(
                        """
                        INSERT INTO chan (ma_nguoi_chan, ma_nguoi_bi_chan)
                        VALUES (%s, %s)
                        RETURNING ma_chan, ma_nguoi_chan, ma_nguoi_bi_chan, ngay_chan;
                        """,
                        (blocker_id, target_id),
                    )
                    block_record = dict(cur.fetchone())
                    already_blocked = False

                # 3. Huy quan he ban be neu dang la ban be (bang ban_be yeu cau a < b)
                user_a, user_b = min(blocker_id, target_id), max(blocker_id, target_id)
                cur.execute(
                    """
                    UPDATE ban_be
                    SET trang_thai = 'Đã hủy',
                        ngay_huy = CURRENT_TIMESTAMP
                    WHERE ma_nguoi_dung_a = %s
                      AND ma_nguoi_dung_b = %s
                      AND trang_thai = 'Đang hoạt động';
                    """,
                    (user_a, user_b),
                )

                # 4. Dong cac loi moi ket ban dang cho giua 2 nguoi
                cur.execute(
                    """
                    UPDATE yeu_cau_ket_ban
                    SET trang_thai = 'Từ chối',
                        ngay_phan_hoi = CURRENT_TIMESTAMP
                    WHERE trang_thai = 'Chờ phản hồi'
                      AND (
                          (ma_nguoi_gui = %s AND ma_nguoi_nhan = %s)
                          OR (ma_nguoi_gui = %s AND ma_nguoi_nhan = %s)
                      );
                    """,
                    (blocker_id, target_id, target_id, blocker_id),
                )

                # 5. Kiem tra phien goi dang hoat dong giua 2 nguoi de ngat ngay
                if active_session_id:
                    cur.execute(
                        """
                        SELECT p.ma_phien, p.loai_phien
                        FROM phien_luyen_tap p
                        JOIN tham_gia tg1 ON tg1.ma_phien = p.ma_phien AND tg1.ma_nguoi_dung = %s
                        JOIN tham_gia tg2 ON tg2.ma_phien = p.ma_phien AND tg2.ma_nguoi_dung = %s
                        WHERE p.ma_phien = %s
                          AND p.trang_thai IN ('Đang kết nối', 'Đổ chuông', 'Đang gọi')
                        LIMIT 1;
                        """,
                        (blocker_id, target_id, active_session_id),
                    )
                else:
                    cur.execute(
                        """
                        SELECT p.ma_phien, p.loai_phien
                        FROM phien_luyen_tap p
                        JOIN tham_gia tg1 ON tg1.ma_phien = p.ma_phien AND tg1.ma_nguoi_dung = %s
                        JOIN tham_gia tg2 ON tg2.ma_phien = p.ma_phien AND tg2.ma_nguoi_dung = %s
                        WHERE p.trang_thai IN ('Đang kết nối', 'Đổ chuông', 'Đang gọi')
                        ORDER BY p.thoi_diem_bat_dau DESC
                        LIMIT 1;
                        """,
                        (blocker_id, target_id),
                    )

                active_session = cur.fetchone()
                terminated_session_id = None
                auto_next = False

                if active_session:
                    terminated_session_id = active_session["ma_phien"]
                    auto_next = active_session["loai_phien"] == "Ghép cặp"

                    cur.execute(
                        """
                        UPDATE phien_luyen_tap
                        SET trang_thai = 'Đã kết thúc',
                            ly_do_ket_thuc = 'Chặn',
                            ma_nguoi_ngat_truoc = %s,
                            thoi_diem_ket_thuc = GREATEST(
                                CURRENT_TIMESTAMP,
                                thoi_diem_bat_dau,
                                COALESCE(thoi_diem_ket_noi, thoi_diem_bat_dau)
                            )
                        WHERE ma_phien = %s;
                        """,
                        (blocker_id, terminated_session_id),
                    )
                    cur.execute(
                        """
                        UPDATE tham_gia
                        SET thoi_diem_roi = CURRENT_TIMESTAMP
                        WHERE ma_phien = %s
                          AND thoi_diem_roi IS NULL;
                        """,
                        (terminated_session_id,),
                    )

            conn.commit()
            return {
                "block": block_record,
                "already_blocked": already_blocked,
                "terminated_session_id": terminated_session_id,
                "auto_next": auto_next,
            }
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def unblock_user(blocker_id: int, target_id: int) -> bool:
        """[MOD-05][BV-02-01] Bo chan nguoi dung (cap nhat ngay_bo_chan, giu lai lich su)."""
        conn = get_db_connection()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE chan
                    SET ngay_bo_chan = CURRENT_TIMESTAMP
                    WHERE ma_nguoi_chan = %s
                      AND ma_nguoi_bi_chan = %s
                      AND ngay_bo_chan IS NULL
                    RETURNING ma_chan;
                    """,
                    (blocker_id, target_id),
                )
                updated = cur.fetchone() is not None
            conn.commit()
            return updated
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def get_blocked_users(blocker_id: int) -> list[dict]:
        """[MOD-05][BV-02-01] Lay danh sach nguoi dung dang bi chan."""
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        c.ma_chan,
                        c.ma_nguoi_bi_chan,
                        c.ngay_chan,
                        nd.ten_hien_thi,
                        nd.anh_dai_dien,
                        nd.ma_trinh_do
                    FROM chan c
                    JOIN nguoi_dung nd ON nd.ma_nguoi_dung = c.ma_nguoi_bi_chan
                    WHERE c.ma_nguoi_chan = %s
                      AND c.ngay_bo_chan IS NULL
                    ORDER BY c.ngay_chan DESC;
                    """,
                    (blocker_id,),
                )
                return [dict(row) for row in cur.fetchall()]
        finally:
            conn.close()
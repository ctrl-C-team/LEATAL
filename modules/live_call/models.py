"""PostgreSQL data access models for modules/live_call (TT-01-01 to TT-03-03)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from .db import db_cursor


VALID_END_REASONS = {
    "Next",
    "Chặn",
    "Kết thúc chủ động",
    "Mất kết nối",
    "Hết chuông",
    "Từ chối",
    "Hủy cuộc gọi",
}

MIN_VALID_SESSION_SECONDS = 10


def _pair_ids(user_a: int, user_b: int) -> tuple[int, int]:
    return (user_a, user_b) if user_a < user_b else (user_b, user_a)


class LiveCallParamModel:
    """Read configurable runtime parameters from tham_so."""

    @staticmethod
    def get_param_int(ma_tham_so: str, default: int) -> int:
        try:
            with db_cursor() as cur:
                cur.execute(
                    "SELECT gia_tri FROM tham_so WHERE ma_tham_so = %s;",
                    (ma_tham_so,),
                )
                row = cur.fetchone()
                if row and row.get("gia_tri") is not None:
                    return int(row["gia_tri"])
        except Exception:
            pass
        return default


class LiveCallSessionModel:
    """CRUD & lifecycle queries for phien_luyen_tap, tham_gia, cau_hoi_mo_dau, su_kien_thong_ke."""

    @staticmethod
    def get_session(ma_phien: int, viewer_id: Optional[int] = None) -> Optional[dict[str, Any]]:
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT p.ma_phien, p.loai_phien, p.ma_chu_de,
                       p.thoi_diem_bat_dau, p.thoi_diem_ket_noi, p.thoi_diem_ket_thuc,
                       p.ly_do_ket_thuc, p.ma_nguoi_ngat_truoc, p.trang_thai,
                       cd.ten_tieng_anh, cd.ten_tieng_viet
                FROM phien_luyen_tap p
                LEFT JOIN chu_de cd ON cd.ma_chu_de = p.ma_chu_de
                WHERE p.ma_phien = %s;
                """,
                (ma_phien,),
            )
            sess = cur.fetchone()
            if not sess:
                return None

            cur.execute(
                """
                SELECT tg.ma_nguoi_dung, tg.vai_tro, tg.thoi_diem_vao, tg.thoi_diem_roi,
                       nd.ten_hien_thi, nd.ma_trinh_do, td.ten_trinh_do,
                       nd.ma_quoc_gia, nd.anh_dai_dien, nd.gioi_thieu,
                       mt.ten_muc_tieu,
                       cdrt.hien_anh_dai_dien, cdrt.hien_gioi_thieu,
                       cdrt.hien_quoc_gia, cdrt.hien_nhom_tuoi, cdrt.hien_chu_de
                FROM tham_gia tg
                JOIN nguoi_dung nd ON nd.ma_nguoi_dung = tg.ma_nguoi_dung
                LEFT JOIN trinh_do td ON td.ma_trinh_do = nd.ma_trinh_do
                LEFT JOIN muc_tieu mt ON mt.ma_muc_tieu = nd.ma_muc_tieu
                LEFT JOIN cai_dat_rieng_tu cdrt ON cdrt.ma_nguoi_dung = nd.ma_nguoi_dung
                WHERE tg.ma_phien = %s
                ORDER BY tg.ma_nguoi_dung ASC;
                """,
                (ma_phien,),
            )
            participants = [dict(r) for r in cur.fetchall()]

            # Respect privacy settings for partner display
            for p in participants:
                if viewer_id is not None and p["ma_nguoi_dung"] != viewer_id:
                    if not p.get("hien_anh_dai_dien"):
                        p["anh_dai_dien"] = None
                    if not p.get("hien_gioi_thieu"):
                        p["gioi_thieu"] = None
                    if not p.get("hien_quoc_gia"):
                        p["ma_quoc_gia"] = None

            result = dict(sess)
            result["participants"] = participants
            if viewer_id is not None:
                result["viewer_participant"] = next(
                    (p for p in participants if p["ma_nguoi_dung"] == viewer_id), None
                )
                result["partner"] = next(
                    (p for p in participants if p["ma_nguoi_dung"] != viewer_id), None
                )
            else:
                result["viewer_participant"] = None
                result["partner"] = None
            return result

    @staticmethod
    def is_participant(ma_phien: int, user_id: int) -> bool:
        with db_cursor() as cur:
            cur.execute(
                "SELECT 1 FROM tham_gia WHERE ma_phien = %s AND ma_nguoi_dung = %s;",
                (ma_phien, user_id),
            )
            return cur.fetchone() is not None

    @staticmethod
    def get_icebreakers(ma_chu_de: Optional[str], limit: int = 5) -> list[dict[str, Any]]:
        with db_cursor() as cur:
            if ma_chu_de:
                cur.execute(
                    """
                    SELECT ma_cau_hoi, ma_chu_de, noi_dung, thu_tu
                    FROM cau_hoi_mo_dau
                    WHERE ma_chu_de = %s
                    ORDER BY thu_tu ASC, ma_cau_hoi ASC
                    LIMIT %s;
                    """,
                    (ma_chu_de, limit),
                )
                rows = [dict(r) for r in cur.fetchall()]
                if rows:
                    return rows

            cur.execute(
                """
                SELECT ch.ma_cau_hoi, ch.ma_chu_de, ch.noi_dung, ch.thu_tu,
                       cd.ten_tieng_anh, cd.ten_tieng_viet
                FROM cau_hoi_mo_dau ch
                JOIN chu_de cd ON cd.ma_chu_de = ch.ma_chu_de
                WHERE cd.trang_thai = 'Hiện'
                ORDER BY ch.thu_tu ASC, ch.ma_cau_hoi ASC
                LIMIT %s;
                """,
                (limit,),
            )
            return [dict(r) for r in cur.fetchall()]

    @staticmethod
    def mark_connected(ma_phien: int, user_id: int) -> Optional[dict[str, Any]]:
        """Record participant join timestamp and set session to 'Đang gọi' + thoi_diem_ket_noi."""
        with db_cursor(commit=True) as cur:
            cur.execute(
                """
                UPDATE tham_gia
                SET thoi_diem_vao = COALESCE(thoi_diem_vao, CURRENT_TIMESTAMP)
                WHERE ma_phien = %s AND ma_nguoi_dung = %s;
                """,
                (ma_phien, user_id),
            )
            cur.execute(
                """
                UPDATE phien_luyen_tap
                SET thoi_diem_ket_noi = COALESCE(thoi_diem_ket_noi, CURRENT_TIMESTAMP),
                    trang_thai = CASE
                        WHEN trang_thai IN ('Đang kết nối', 'Đổ chuông') THEN 'Đang gọi'
                        ELSE trang_thai
                    END
                WHERE ma_phien = %s
                RETURNING ma_phien, loai_phien, thoi_diem_bat_dau, thoi_diem_ket_noi,
                          thoi_diem_ket_thuc, trang_thai, ly_do_ket_thuc;
                """,
                (ma_phien,),
            )
            row = cur.fetchone()
            return dict(row) if row else None

    @staticmethod
    def finish_session(
        ma_phien: int,
        actor_user_id: Optional[int],
        ly_do_ket_thuc: str,
        never_connected: bool = False,
    ) -> Optional[dict[str, Any]]:
        """End a practice session, respecting all CHECK constraints and duration rules."""
        if ly_do_ket_thuc not in VALID_END_REASONS:
            raise ValueError(f"Lý do kết thúc không hợp lệ: {ly_do_ket_thuc}")

        with db_cursor(commit=True) as cur:
            cur.execute(
                """
                SELECT ma_phien, loai_phien, thoi_diem_bat_dau, thoi_diem_ket_noi,
                       thoi_diem_ket_thuc, trang_thai
                FROM phien_luyen_tap
                WHERE ma_phien = %s
                FOR UPDATE;
                """,
                (ma_phien,),
            )
            existing = cur.fetchone()
            if not existing:
                return None

            if existing["trang_thai"] in ("Đã kết thúc", "Không kết nối"):
                return dict(existing)

            has_connected = existing["thoi_diem_ket_noi"] is not None and not never_connected
            final_status = "Đã kết thúc" if has_connected else "Không kết nối"

            cur.execute(
                """
                UPDATE phien_luyen_tap
                SET thoi_diem_ket_thuc = GREATEST(
                        CURRENT_TIMESTAMP,
                        COALESCE(thoi_diem_ket_noi, thoi_diem_bat_dau)
                    ),
                    ly_do_ket_thuc = %s,
                    ma_nguoi_ngat_truoc = COALESCE(ma_nguoi_ngat_truoc, %s),
                    trang_thai = %s
                WHERE ma_phien = %s
                RETURNING ma_phien, loai_phien, ma_chu_de,
                          thoi_diem_bat_dau, thoi_diem_ket_noi, thoi_diem_ket_thuc,
                          ly_do_ket_thuc, ma_nguoi_ngat_truoc, trang_thai;
                """,
                (ly_do_ket_thuc, actor_user_id, final_status, ma_phien),
            )
            updated = dict(cur.fetchone())

            cur.execute(
                """
                UPDATE tham_gia
                SET thoi_diem_roi = COALESCE(thoi_diem_roi, CURRENT_TIMESTAMP)
                WHERE ma_phien = %s;
                """,
                (ma_phien,),
            )

            # Compute duration (missed/unconnected calls have 0 valid duration)
            duration_sec = 0.0
            if updated["thoi_diem_ket_noi"] and updated["thoi_diem_ket_thuc"]:
                duration_sec = max(
                    0.0,
                    (updated["thoi_diem_ket_thuc"] - updated["thoi_diem_ket_noi"]).total_seconds(),
                )
            updated["duration_seconds"] = round(duration_sec, 2)
            updated["is_valid_session"] = bool(
                updated["trang_thai"] == "Đã kết thúc" and duration_sec >= MIN_VALID_SESSION_SECONDS
            )

            # Log analytics event into su_kien_thong_ke
            if actor_user_id is not None:
                event_type = (
                    "CALL_NEXT"
                    if ly_do_ket_thuc == "Next"
                    else "CALL_DISCONNECT"
                    if ly_do_ket_thuc == "Mất kết nối"
                    else "CALL_MISSED"
                    if ly_do_ket_thuc in ("Hết chuông", "Từ chối", "Hủy cuộc gọi")
                    else "CALL_END"
                )
                cur.execute(
                    """
                    INSERT INTO su_kien_thong_ke (ma_nguoi_dung, loai_su_kien, phan_nhom, gia_tri)
                    VALUES (%s, %s, %s, %s);
                    """,
                    (
                        actor_user_id,
                        event_type,
                        f"{updated['loai_phien']}:{ly_do_ket_thuc}",
                        round(duration_sec, 2) if updated["is_valid_session"] else 0,
                    ),
                )
            return updated

    @staticmethod
    def are_active_friends_and_unblocked(user_a: int, user_b: int) -> tuple[bool, Optional[str]]:
        """Verify two users are active friends and neither has blocked the other."""
        if user_a == user_b:
            return False, "Không thể tự gọi cho chính mình."
        low, high = _pair_ids(user_a, user_b)
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT 1 FROM chan
                WHERE ngay_bo_chan IS NULL
                  AND ((ma_nguoi_chan = %s AND ma_nguoi_bi_chan = %s)
                    OR (ma_nguoi_chan = %s AND ma_nguoi_bi_chan = %s))
                LIMIT 1;
                """,
                (user_a, user_b, user_b, user_a),
            )
            if cur.fetchone():
                return False, "Không thể gọi vì một trong hai người đã chặn nhau."

            cur.execute(
                """
                SELECT 1 FROM ban_be
                WHERE ma_nguoi_dung_a = %s AND ma_nguoi_dung_b = %s
                  AND trang_thai = 'Đang hoạt động'
                LIMIT 1;
                """,
                (low, high),
            )
            if not cur.fetchone():
                return False, "Chỉ có thể gọi trực tiếp cho người đã là bạn bè."

            return True, None

    @staticmethod
    def create_direct_friend_call(
        caller_id: int,
        callee_id: int,
        ma_chu_de: Optional[str] = None,
    ) -> dict[str, Any]:
        """Create a 'Gọi bạn bè' session in 'Đổ chuông' state (TT-02-01)."""
        with db_cursor(commit=True) as cur:
            cur.execute(
                """
                INSERT INTO phien_luyen_tap (loai_phien, ma_chu_de, trang_thai)
                VALUES ('Gọi bạn bè', %s, 'Đổ chuông')
                RETURNING ma_phien, loai_phien, ma_chu_de, thoi_diem_bat_dau, trang_thai;
                """,
                (ma_chu_de,),
            )
            sess = dict(cur.fetchone())
            ma_phien = sess["ma_phien"]

            cur.execute(
                """
                INSERT INTO tham_gia (ma_phien, ma_nguoi_dung, vai_tro, thoi_diem_vao)
                VALUES (%s, %s, 'Người gọi', CURRENT_TIMESTAMP),
                       (%s, %s, 'Người nhận', NULL);
                """,
                (ma_phien, caller_id, ma_phien, callee_id),
            )
            cur.execute(
                """
                INSERT INTO su_kien_thong_ke (ma_nguoi_dung, loai_su_kien, phan_nhom, gia_tri)
                VALUES (%s, 'DIRECT_CALL_INIT', 'Gọi bạn bè', 1);
                """,
                (caller_id,),
            )
            return sess

    @staticmethod
    def log_feature_event(
        user_id: int,
        loai_su_kien: str,
        phan_nhom: Optional[str] = None,
        gia_tri: Optional[float] = None,
    ) -> None:
        """Record an in-call feature usage event (screen share, filter, chat, reconnect) in su_kien_thong_ke."""
        with db_cursor(commit=True) as cur:
            cur.execute(
                """
                INSERT INTO su_kien_thong_ke (ma_nguoi_dung, loai_su_kien, phan_nhom, gia_tri)
                VALUES (%s, %s, %s, %s);
                """,
                (user_id, loai_su_kien[:30], (phan_nhom or "")[:100] or None, gia_tri),
            )

    @staticmethod
    def list_friends_for_call(user_id: int) -> list[dict[str, Any]]:
        """List active friends that the user can directly call."""
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT
                    CASE WHEN bb.ma_nguoi_dung_a = %s THEN bb.ma_nguoi_dung_b ELSE bb.ma_nguoi_dung_a END AS ma_nguoi_dung,
                    nd.ten_hien_thi,
                    nd.ma_trinh_do,
                    mt.ten_muc_tieu
                FROM ban_be bb
                JOIN nguoi_dung nd
                  ON nd.ma_nguoi_dung = CASE WHEN bb.ma_nguoi_dung_a = %s THEN bb.ma_nguoi_dung_b ELSE bb.ma_nguoi_dung_a END
                LEFT JOIN muc_tieu mt ON mt.ma_muc_tieu = nd.ma_muc_tieu
                WHERE (bb.ma_nguoi_dung_a = %s OR bb.ma_nguoi_dung_b = %s)
                  AND bb.trang_thai = 'Đang hoạt động'
                  AND nd.trang_thai_tai_khoan = 'Hoạt động'
                ORDER BY nd.ten_hien_thi ASC;
                """,
                (user_id, user_id, user_id, user_id),
            )
            return [dict(r) for r in cur.fetchall()]

    @staticmethod
    def list_recent_sessions(user_id: int, limit: int = 10) -> list[dict[str, Any]]:
        """List recent practice sessions for the call lobby."""
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT p.ma_phien, p.loai_phien, p.trang_thai, p.ly_do_ket_thuc,
                       p.thoi_diem_bat_dau, p.thoi_diem_ket_noi, p.thoi_diem_ket_thuc,
                       cd.ten_tieng_viet AS chu_de_vi,
                       partner_nd.ten_hien_thi AS partner_name,
                       partner_nd.ma_trinh_do AS partner_level
                FROM tham_gia tg
                JOIN phien_luyen_tap p ON p.ma_phien = tg.ma_phien
                LEFT JOIN chu_de cd ON cd.ma_chu_de = p.ma_chu_de
                LEFT JOIN tham_gia partner_tg
                  ON partner_tg.ma_phien = p.ma_phien AND partner_tg.ma_nguoi_dung <> %s
                LEFT JOIN nguoi_dung partner_nd
                  ON partner_nd.ma_nguoi_dung = partner_tg.ma_nguoi_dung
                WHERE tg.ma_nguoi_dung = %s
                ORDER BY p.thoi_diem_bat_dau DESC
                LIMIT %s;
                """,
                (user_id, user_id, limit),
            )
            return [dict(r) for r in cur.fetchall()]

    @staticmethod
    def get_user_basic(user_id: int) -> Optional[dict[str, Any]]:
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT ma_nguoi_dung, email, ten_hien_thi, ma_trinh_do, trang_thai_tai_khoan
                FROM nguoi_dung
                WHERE ma_nguoi_dung = %s;
                """,
                (user_id,),
            )
            row = cur.fetchone()
            return dict(row) if row else None

    @staticmethod
    def list_dev_users(limit: int = 20) -> list[dict[str, Any]]:
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT ma_nguoi_dung, email, ten_hien_thi, ma_trinh_do, trang_thai_tai_khoan
                FROM nguoi_dung
                ORDER BY ma_nguoi_dung ASC
                LIMIT %s;
                """,
                (limit,),
            )
            return [dict(r) for r in cur.fetchall()]

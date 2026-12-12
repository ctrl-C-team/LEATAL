"""Data access models for matching_social (KN-01-01 to KN-05-01)."""

from __future__ import annotations

from datetime import date
from typing import Any, Optional

from .db import db_cursor


def _pair_ids(user_1: int, user_2: int) -> tuple[int, int]:
    """Return ordered user IDs (a < b) to satisfy ban_be CHECK constraint."""
    return (user_1, user_2) if user_1 < user_2 else (user_2, user_1)


def _compute_age(birth_date: Optional[date]) -> Optional[int]:
    if not birth_date:
        return None
    today = date.today()
    return today.year - birth_date.year - (
        (today.month, today.day) < (birth_date.month, birth_date.day)
    )


class CatalogModel:
    """Read catalogs and system parameters needed by matching & social features."""

    @staticmethod
    def get_matching_catalogs() -> dict[str, Any]:
        with db_cursor() as cur:
            cur.execute(
                "SELECT ma_trinh_do, ten_trinh_do, thu_tu "
                "FROM trinh_do WHERE trang_thai = 'Hiện' ORDER BY thu_tu;"
            )
            levels = cur.fetchall()

            cur.execute(
                "SELECT ma_nhom_tuoi, ten_nhom, tu_tuoi, den_tuoi "
                "FROM nhom_tuoi WHERE trang_thai = 'Hiện' ORDER BY tu_tuoi;"
            )
            age_groups = cur.fetchall()

            cur.execute(
                "SELECT ma_chu_de, ten_tieng_anh, ten_tieng_viet, ma_trinh_do_tu, ma_trinh_do_den "
                "FROM chu_de WHERE trang_thai = 'Hiện' ORDER BY ma_chu_de;"
            )
            topics = cur.fetchall()

            cur.execute(
                "SELECT ma_muc_tieu, ten_muc_tieu "
                "FROM muc_tieu WHERE trang_thai = 'Hiện' ORDER BY ma_muc_tieu;"
            )
            goals = cur.fetchall()

            return {
                "levels": [dict(r) for r in levels],
                "age_groups": [dict(r) for r in age_groups],
                "topics": [dict(r) for r in topics],
                "goals": [dict(r) for r in goals],
            }

    @staticmethod
    def get_param_int(ma_tham_so: str, default: int) -> int:
        with db_cursor() as cur:
            cur.execute(
                "SELECT gia_tri FROM tham_so WHERE ma_tham_so = %s;",
                (ma_tham_so,),
            )
            row = cur.fetchone()
            if not row:
                return default
            try:
                return int(row["gia_tri"])
            except (TypeError, ValueError):
                return default

    @staticmethod
    def get_banned_keywords() -> list[str]:
        with db_cursor() as cur:
            cur.execute(
                "SELECT tu_khoa FROM tu_khoa_cam WHERE trang_thai = 'Hiện';"
            )
            return [r["tu_khoa"] for r in cur.fetchall()]


class MatchingCriteriaModel:
    """KN-01-01: Manage matching filters (tieu_chi_ghep, tieu_chi_nhom_tuoi, tieu_chi_chu_de)."""

    @staticmethod
    def get_criteria(user_id: int) -> dict[str, Any]:
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT tc.ma_nguoi_dung, tc.ma_trinh_do_tu, tc.ma_trinh_do_den, tc.ma_quoc_gia,
                       td_tu.thu_tu AS thu_tu_tu, td_den.thu_tu AS thu_tu_den
                FROM tieu_chi_ghep tc
                LEFT JOIN trinh_do td_tu ON td_tu.ma_trinh_do = tc.ma_trinh_do_tu
                LEFT JOIN trinh_do td_den ON td_den.ma_trinh_do = tc.ma_trinh_do_den
                WHERE tc.ma_nguoi_dung = %s;
                """,
                (user_id,),
            )
            base = cur.fetchone()

            cur.execute(
                "SELECT ma_nhom_tuoi FROM tieu_chi_nhom_tuoi WHERE ma_nguoi_dung = %s;",
                (user_id,),
            )
            age_groups = [r["ma_nhom_tuoi"] for r in cur.fetchall()]

            cur.execute(
                "SELECT ma_chu_de FROM tieu_chi_chu_de WHERE ma_nguoi_dung = %s;",
                (user_id,),
            )
            topics = [r["ma_chu_de"] for r in cur.fetchall()]

            if not base:
                return {
                    "ma_nguoi_dung": user_id,
                    "ma_trinh_do_tu": None,
                    "ma_trinh_do_den": None,
                    "ma_quoc_gia": None,
                    "thu_tu_tu": None,
                    "thu_tu_den": None,
                    "age_groups": age_groups,
                    "topics": topics,
                }
            result = dict(base)
            result["age_groups"] = age_groups
            result["topics"] = topics
            return result

    @staticmethod
    def save_criteria(
        user_id: int,
        ma_trinh_do_tu: Optional[str],
        ma_trinh_do_den: Optional[str],
        ma_quoc_gia: Optional[str],
        age_groups: list[str],
        topics: list[str],
    ) -> dict[str, Any]:
        country = ma_quoc_gia.strip().upper()[:2] if ma_quoc_gia and ma_quoc_gia.strip() else None
        level_from = ma_trinh_do_tu or None
        level_to = ma_trinh_do_den or None

        with db_cursor(commit=True) as cur:
            if level_from and level_to:
                cur.execute(
                    "SELECT ma_trinh_do, thu_tu FROM trinh_do WHERE ma_trinh_do IN (%s, %s);",
                    (level_from, level_to),
                )
                order_map = {r["ma_trinh_do"]: r["thu_tu"] for r in cur.fetchall()}
                if (
                    level_from in order_map
                    and level_to in order_map
                    and order_map[level_from] > order_map[level_to]
                ):
                    level_from, level_to = level_to, level_from

            cur.execute(
                """
                INSERT INTO tieu_chi_ghep (ma_nguoi_dung, ma_trinh_do_tu, ma_trinh_do_den, ma_quoc_gia)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (ma_nguoi_dung) DO UPDATE SET
                    ma_trinh_do_tu = EXCLUDED.ma_trinh_do_tu,
                    ma_trinh_do_den = EXCLUDED.ma_trinh_do_den,
                    ma_quoc_gia = EXCLUDED.ma_quoc_gia;
                """,
                (user_id, level_from, level_to, country),
            )

            cur.execute("DELETE FROM tieu_chi_nhom_tuoi WHERE ma_nguoi_dung = %s;", (user_id,))
            for ag in dict.fromkeys(age_groups):
                if ag:
                    cur.execute(
                        "INSERT INTO tieu_chi_nhom_tuoi (ma_nguoi_dung, ma_nhom_tuoi) VALUES (%s, %s) ON CONFLICT DO NOTHING;",
                        (user_id, ag),
                    )

            cur.execute("DELETE FROM tieu_chi_chu_de WHERE ma_nguoi_dung = %s;", (user_id,))
            for tp in dict.fromkeys(topics):
                if tp:
                    cur.execute(
                        "INSERT INTO tieu_chi_chu_de (ma_nguoi_dung, ma_chu_de) VALUES (%s, %s) ON CONFLICT DO NOTHING;",
                        (user_id, tp),
                    )

        return MatchingCriteriaModel.get_criteria(user_id)


class MatchingDataModel:
    """KN-02-01..03: Fetch learner profiles, exclusion lists, and create call sessions."""

    @staticmethod
    def get_learner_match_profile(user_id: int) -> Optional[dict[str, Any]]:
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT nd.ma_nguoi_dung, nd.ten_hien_thi, nd.ngay_sinh, nd.ma_trinh_do,
                       td.ten_trinh_do, td.thu_tu AS trinh_do_thu_tu,
                       nd.ma_muc_tieu, mt.ten_muc_tieu, nd.ma_quoc_gia,
                       nd.anh_dai_dien, nd.trang_thai_tai_khoan
                FROM nguoi_dung nd
                LEFT JOIN trinh_do td ON td.ma_trinh_do = nd.ma_trinh_do
                LEFT JOIN muc_tieu mt ON mt.ma_muc_tieu = nd.ma_muc_tieu
                WHERE nd.ma_nguoi_dung = %s;
                """,
                (user_id,),
            )
            user = cur.fetchone()
            if not user:
                return None

            cur.execute(
                "SELECT ma_chu_de FROM quan_tam WHERE ma_nguoi_dung = %s ORDER BY muc_do_uu_tien;",
                (user_id,),
            )
            interests = [r["ma_chu_de"] for r in cur.fetchall()]

            age = _compute_age(user["ngay_sinh"])
            age_group = None
            if age is not None:
                cur.execute(
                    """
                    SELECT ma_nhom_tuoi FROM nhom_tuoi
                    WHERE trang_thai = 'Hiện'
                      AND tu_tuoi <= %s
                      AND (den_tuoi IS NULL OR den_tuoi >= %s)
                    ORDER BY tu_tuoi LIMIT 1;
                    """,
                    (age, age),
                )
                ag_row = cur.fetchone()
                age_group = ag_row["ma_nhom_tuoi"] if ag_row else None

            profile = dict(user)
            profile["interests"] = interests
            profile["age"] = age
            profile["ma_nhom_tuoi"] = age_group
            profile["criteria"] = MatchingCriteriaModel.get_criteria(user_id)
            return profile

    @staticmethod
    def is_user_restricted_from_matching(user_id: int) -> Optional[str]:
        """Return restriction reason if user cannot join matching queue, else None."""
        with db_cursor() as cur:
            cur.execute(
                "SELECT trang_thai_tai_khoan FROM nguoi_dung WHERE ma_nguoi_dung = %s;",
                (user_id,),
            )
            row = cur.fetchone()
            if not row:
                return "Tài khoản không tồn tại."
            if row["trang_thai_tai_khoan"] != "Hoạt động":
                return f"Tài khoản đang ở trạng thái '{row['trang_thai_tai_khoan']}', không thể ghép cặp."

            cur.execute(
                """
                SELECT bien_phap, ngay_het_han
                FROM nhat_ky_kiem_duyet
                WHERE ma_tai_khoan_bi_xu_ly = %s
                  AND bien_phap IN ('Tạm khóa', 'Khóa vĩnh viễn', 'Hạn chế ghép', 'Mở khóa', 'Gỡ hạn chế', 'Gỡ chế tài')
                ORDER BY ngay_xu_ly DESC, ma_nhat_ky DESC
                LIMIT 1;
                """,
                (user_id,),
            )
            sanction = cur.fetchone()
            if sanction and sanction["bien_phap"] in ("Tạm khóa", "Khóa vĩnh viễn", "Hạn chế ghép"):
                if sanction["bien_phap"] == "Khóa vĩnh viễn":
                    return "Tài khoản đã bị khóa vĩnh viễn."
                if sanction["ngay_het_han"] is None:
                    return f"Tài khoản đang bị {sanction['bien_phap'].lower()}."
                cur.execute("SELECT CURRENT_TIMESTAMP < %s AS active;", (sanction["ngay_het_han"],))
                active_row = cur.fetchone()
                if active_row and active_row["active"]:
                    return f"Tài khoản đang bị {sanction['bien_phap'].lower()} đến {sanction['ngay_het_han']}."
        return None

    @staticmethod
    def get_excluded_partner_ids(user_id: int, next_cooldown_minutes: int = 30) -> set[int]:
        """Return user IDs blocked in either direction or Next-ed within cooldown window."""
        excluded: set[int] = {user_id}
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT CASE
                           WHEN ma_nguoi_chan = %s THEN ma_nguoi_bi_chan
                           ELSE ma_nguoi_chan
                       END AS other_id
                FROM chan
                WHERE ngay_bo_chan IS NULL
                  AND (ma_nguoi_chan = %s OR ma_nguoi_bi_chan = %s);
                """,
                (user_id, user_id, user_id),
            )
            for row in cur.fetchall():
                excluded.add(row["other_id"])

            cur.execute(
                """
                SELECT DISTINCT tg2.ma_nguoi_dung AS other_id
                FROM phien_luyen_tap plt
                JOIN tham_gia tg1 ON tg1.ma_phien = plt.ma_phien AND tg1.ma_nguoi_dung = %s
                JOIN tham_gia tg2 ON tg2.ma_phien = plt.ma_phien AND tg2.ma_nguoi_dung <> %s
                WHERE plt.ly_do_ket_thuc = 'Next'
                  AND plt.thoi_diem_ket_thuc >= CURRENT_TIMESTAMP - (%s * INTERVAL '1 minute');
                """,
                (user_id, user_id, next_cooldown_minutes),
            )
            for row in cur.fetchall():
                excluded.add(row["other_id"])

        return excluded

    @staticmethod
    def create_matched_session(
        user_a_id: int,
        user_b_id: int,
        ma_chu_de: Optional[str] = None,
    ) -> int:
        """Insert phien_luyen_tap and two tham_gia rows; return new ma_phien (session_id)."""
        with db_cursor(commit=True) as cur:
            cur.execute(
                """
                INSERT INTO phien_luyen_tap (loai_phien, ma_chu_de, trang_thai)
                VALUES ('Ghép cặp', %s, 'Đang kết nối')
                RETURNING ma_phien;
                """,
                (ma_chu_de,),
            )
            ma_phien = cur.fetchone()["ma_phien"]

            cur.execute(
                """
                INSERT INTO tham_gia (ma_phien, ma_nguoi_dung, vai_tro, thoi_diem_vao)
                VALUES (%s, %s, 'Được ghép', CURRENT_TIMESTAMP),
                       (%s, %s, 'Được ghép', CURRENT_TIMESTAMP);
                """,
                (ma_phien, user_a_id, ma_phien, user_b_id),
            )

            cur.execute(
                """
                INSERT INTO su_kien_thong_ke (ma_nguoi_dung, loai_su_kien, phan_nhom, gia_tri)
                VALUES (%s, 'GHEP_CAP_THANH_CONG', %s, 1),
                       (%s, 'GHEP_CAP_THANH_CONG', %s, 1);
                """,
                (user_a_id, ma_chu_de, user_b_id, ma_chu_de),
            )
            return int(ma_phien)

    @staticmethod
    def get_session_overview(ma_phien: int, current_user_id: int) -> Optional[dict[str, Any]]:
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT plt.ma_phien, plt.loai_phien, plt.ma_chu_de, plt.trang_thai, plt.thoi_diem_bat_dau,
                       cd.ten_tieng_anh, cd.ten_tieng_viet
                FROM phien_luyen_tap plt
                LEFT JOIN chu_de cd ON cd.ma_chu_de = plt.ma_chu_de
                WHERE plt.ma_phien = %s;
                """,
                (ma_phien,),
            )
            session_row = cur.fetchone()
            if not session_row:
                return None

            cur.execute(
                """
                SELECT nd.ma_nguoi_dung, nd.ten_hien_thi, nd.ma_trinh_do, nd.anh_dai_dien, tg.vai_tro
                FROM tham_gia tg
                JOIN nguoi_dung nd ON nd.ma_nguoi_dung = tg.ma_nguoi_dung
                WHERE tg.ma_phien = %s;
                """,
                (ma_phien,),
            )
            participants = [dict(r) for r in cur.fetchall()]
            if not any(p["ma_nguoi_dung"] == current_user_id for p in participants):
                return None

            partner = next((p for p in participants if p["ma_nguoi_dung"] != current_user_id), None)
            data = dict(session_row)
            data["partner"] = partner
            data["participants"] = participants
            return data


class SocialBlockHelper:
    """Block checks used across friend requests, search, and chat."""

    @staticmethod
    def is_blocked_between(user_a: int, user_b: int) -> bool:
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
            return cur.fetchone() is not None


class FriendModel:
    """KN-03-01..03: Friend requests, friend list, and unfriend."""

    @staticmethod
    def are_friends(user_a: int, user_b: int) -> bool:
        id_a, id_b = _pair_ids(user_a, user_b)
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT 1 FROM ban_be
                WHERE ma_nguoi_dung_a = %s AND ma_nguoi_dung_b = %s
                  AND trang_thai = 'Đang hoạt động'
                LIMIT 1;
                """,
                (id_a, id_b),
            )
            return cur.fetchone() is not None

    @staticmethod
    def send_friend_request(
        sender_id: int,
        receiver_id: int,
        loi_nhan_ngan: Optional[str] = None,
    ) -> dict[str, Any]:
        if sender_id == receiver_id:
            raise ValueError("Không thể gửi lời mời kết bạn cho chính mình.")
        if SocialBlockHelper.is_blocked_between(sender_id, receiver_id):
            raise ValueError("Không thể gửi lời mời do có trạng thái chặn giữa hai tài khoản.")
        if FriendModel.are_friends(sender_id, receiver_id):
            raise ValueError("Hai bạn đã là bạn bè.")

        note = loi_nhan_ngan.strip()[:100] if loi_nhan_ngan and loi_nhan_ngan.strip() else None

        with db_cursor(commit=True) as cur:
            cur.execute(
                "SELECT ten_hien_thi, trang_thai_tai_khoan FROM nguoi_dung WHERE ma_nguoi_dung = %s;",
                (receiver_id,),
            )
            target = cur.fetchone()
            if not target or target["trang_thai_tai_khoan"] != "Hoạt động":
                raise ValueError("Người nhận không tồn tại hoặc không ở trạng thái hoạt động.")

            cur.execute(
                """
                SELECT ma_loi_moi, ma_nguoi_gui
                FROM yeu_cau_ket_ban
                WHERE trang_thai = 'Chờ phản hồi'
                  AND ((ma_nguoi_gui = %s AND ma_nguoi_nhan = %s)
                    OR (ma_nguoi_gui = %s AND ma_nguoi_nhan = %s))
                LIMIT 1;
                """,
                (sender_id, receiver_id, receiver_id, sender_id),
            )
            existing = cur.fetchone()
            if existing:
                if existing["ma_nguoi_gui"] == sender_id:
                    raise ValueError("Bạn đã gửi lời mời kết bạn cho người này rồi.")
                raise ValueError("Người này đã gửi lời mời kết bạn cho bạn. Hãy chấp nhận ở mục lời mời.")

            cur.execute(
                """
                INSERT INTO yeu_cau_ket_ban (ma_nguoi_gui, ma_nguoi_nhan, loi_nhan_ngan, trang_thai)
                VALUES (%s, %s, %s, 'Chờ phản hồi')
                RETURNING ma_loi_moi, ma_nguoi_gui, ma_nguoi_nhan, loi_nhan_ngan, trang_thai, ngay_gui;
                """,
                (sender_id, receiver_id, note),
            )
            request_row = dict(cur.fetchone())

            cur.execute("SELECT ten_hien_thi FROM nguoi_dung WHERE ma_nguoi_dung = %s;", (sender_id,))
            sender_row = cur.fetchone()
            sender_name = (sender_row["ten_hien_thi"] if sender_row else None) or f"Người dùng #{sender_id}"

            cur.execute(
                """
                INSERT INTO thong_bao (ma_nguoi_dung, ma_nhom_thong_bao, noi_dung)
                VALUES (%s, 'FRIEND', %s);
                """,
                (receiver_id, f"{sender_name} đã gửi cho bạn lời mời kết bạn."),
            )
            return request_row

    @staticmethod
    def list_requests(user_id: int) -> dict[str, list[dict[str, Any]]]:
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT yk.ma_loi_moi, yk.ma_nguoi_gui, yk.ma_nguoi_nhan, yk.loi_nhan_ngan, yk.ngay_gui,
                       nd.ten_hien_thi, nd.ma_trinh_do,
                       CASE WHEN COALESCE(cd.hien_anh_dai_dien, FALSE) THEN nd.anh_dai_dien ELSE NULL END AS anh_dai_dien
                FROM yeu_cau_ket_ban yk
                JOIN nguoi_dung nd ON nd.ma_nguoi_dung = yk.ma_nguoi_gui
                LEFT JOIN cai_dat_rieng_tu cd ON cd.ma_nguoi_dung = nd.ma_nguoi_dung
                WHERE yk.ma_nguoi_nhan = %s
                  AND yk.trang_thai = 'Chờ phản hồi'
                  AND nd.trang_thai_tai_khoan = 'Hoạt động'
                ORDER BY yk.ngay_gui DESC;
                """,
                (user_id,),
            )
            incoming = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT yk.ma_loi_moi, yk.ma_nguoi_gui, yk.ma_nguoi_nhan, yk.loi_nhan_ngan, yk.ngay_gui,
                       nd.ten_hien_thi, nd.ma_trinh_do,
                       CASE WHEN COALESCE(cd.hien_anh_dai_dien, FALSE) THEN nd.anh_dai_dien ELSE NULL END AS anh_dai_dien
                FROM yeu_cau_ket_ban yk
                JOIN nguoi_dung nd ON nd.ma_nguoi_dung = yk.ma_nguoi_nhan
                LEFT JOIN cai_dat_rieng_tu cd ON cd.ma_nguoi_dung = nd.ma_nguoi_dung
                WHERE yk.ma_nguoi_gui = %s
                  AND yk.trang_thai = 'Chờ phản hồi'
                  AND nd.trang_thai_tai_khoan = 'Hoạt động'
                ORDER BY yk.ngay_gui DESC;
                """,
                (user_id,),
            )
            outgoing = [dict(r) for r in cur.fetchall()]

            return {"incoming": incoming, "outgoing": outgoing}

    @staticmethod
    def respond_request(request_id: int, current_user_id: int, action: str) -> dict[str, Any]:
        """Handle 'accept', 'reject' (by receiver) or 'cancel' (by sender)."""
        if action not in ("accept", "reject", "cancel"):
            raise ValueError("Hành động không hợp lệ.")

        with db_cursor(commit=True) as cur:
            cur.execute(
                """
                SELECT ma_loi_moi, ma_nguoi_gui, ma_nguoi_nhan, trang_thai
                FROM yeu_cau_ket_ban
                WHERE ma_loi_moi = %s FOR UPDATE;
                """,
                (request_id,),
            )
            req = cur.fetchone()
            if not req:
                raise ValueError("Không tìm thấy lời mời kết bạn.")
            if req["trang_thai"] != "Chờ phản hồi":
                raise ValueError("Lời mời kết bạn đã được xử lý trước đó.")

            if action == "cancel":
                if req["ma_nguoi_gui"] != current_user_id:
                    raise PermissionError("Chỉ người gửi mới có quyền thu hồi lời mời.")
                cur.execute(
                    """
                    UPDATE yeu_cau_ket_ban
                    SET trang_thai = 'Thu hồi', ngay_phan_hoi = CURRENT_TIMESTAMP
                    WHERE ma_loi_moi = %s;
                    """,
                    (request_id,),
                )
                return {"ma_loi_moi": request_id, "trang_thai": "Thu hồi"}

            if req["ma_nguoi_nhan"] != current_user_id:
                raise PermissionError("Chỉ người nhận mới có quyền phản hồi lời mời này.")

            if action == "reject":
                cur.execute(
                    """
                    UPDATE yeu_cau_ket_ban
                    SET trang_thai = 'Từ chối', ngay_phan_hoi = CURRENT_TIMESTAMP
                    WHERE ma_loi_moi = %s;
                    """,
                    (request_id,),
                )
                return {"ma_loi_moi": request_id, "trang_thai": "Từ chối"}

            # Accept
            if SocialBlockHelper.is_blocked_between(req["ma_nguoi_gui"], req["ma_nguoi_nhan"]):
                raise ValueError("Không thể kết bạn khi đang có trạng thái chặn.")

            cur.execute(
                """
                UPDATE yeu_cau_ket_ban
                SET trang_thai = 'Chấp nhận', ngay_phan_hoi = CURRENT_TIMESTAMP
                WHERE ma_loi_moi = %s;
                """,
                (request_id,),
            )

            id_a, id_b = _pair_ids(req["ma_nguoi_gui"], req["ma_nguoi_nhan"])
            cur.execute(
                """
                INSERT INTO ban_be (ma_nguoi_dung_a, ma_nguoi_dung_b, trang_thai, ngay_ket_ban, ngay_huy)
                VALUES (%s, %s, 'Đang hoạt động', CURRENT_TIMESTAMP, NULL)
                ON CONFLICT (ma_nguoi_dung_a, ma_nguoi_dung_b) DO UPDATE SET
                    trang_thai = 'Đang hoạt động',
                    ngay_ket_ban = CURRENT_TIMESTAMP,
                    ngay_huy = NULL
                RETURNING ma_quan_he;
                """,
                (id_a, id_b),
            )
            ma_quan_he = cur.fetchone()["ma_quan_he"]

            cur.execute(
                """
                INSERT INTO cuoc_tro_chuyen (ma_quan_he)
                VALUES (%s)
                ON CONFLICT (ma_quan_he) DO NOTHING;
                """,
                (ma_quan_he,),
            )
            cur.execute(
                "SELECT ma_cuoc_tro_chuyen FROM cuoc_tro_chuyen WHERE ma_quan_he = %s;",
                (ma_quan_he,),
            )
            ma_cuoc_tro_chuyen = cur.fetchone()["ma_cuoc_tro_chuyen"]

            cur.execute("SELECT ten_hien_thi FROM nguoi_dung WHERE ma_nguoi_dung = %s;", (current_user_id,))
            accepter = cur.fetchone()
            accepter_name = (accepter["ten_hien_thi"] if accepter else None) or f"Người dùng #{current_user_id}"
            cur.execute(
                """
                INSERT INTO thong_bao (ma_nguoi_dung, ma_nhom_thong_bao, noi_dung)
                VALUES (%s, 'FRIEND', %s);
                """,
                (req["ma_nguoi_gui"], f"{accepter_name} đã chấp nhận lời mời kết bạn của bạn."),
            )

            return {
                "ma_loi_moi": request_id,
                "trang_thai": "Chấp nhận",
                "ma_quan_he": ma_quan_he,
                "ma_cuoc_tro_chuyen": ma_cuoc_tro_chuyen,
            }

    @staticmethod
    def list_friends(user_id: int) -> list[dict[str, Any]]:
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT bb.ma_quan_he, bb.ngay_ket_ban, ctc.ma_cuoc_tro_chuyen,
                       nd.ma_nguoi_dung, nd.ten_hien_thi, nd.ma_trinh_do,
                       mt.ten_muc_tieu,
                       CASE WHEN COALESCE(cd.hien_anh_dai_dien, FALSE) THEN nd.anh_dai_dien ELSE NULL END AS anh_dai_dien,
                       CASE WHEN COALESCE(cd.hien_quoc_gia, FALSE) THEN nd.ma_quoc_gia ELSE NULL END AS ma_quoc_gia,
                       COALESCE(cd.hien_trang_thai_truc_tuyen, FALSE) AS cho_phep_hien_online
                FROM ban_be bb
                JOIN nguoi_dung nd ON nd.ma_nguoi_dung = (
                    CASE WHEN bb.ma_nguoi_dung_a = %s THEN bb.ma_nguoi_dung_b ELSE bb.ma_nguoi_dung_a END
                )
                LEFT JOIN muc_tieu mt ON mt.ma_muc_tieu = nd.ma_muc_tieu
                LEFT JOIN cai_dat_rieng_tu cd ON cd.ma_nguoi_dung = nd.ma_nguoi_dung
                LEFT JOIN cuoc_tro_chuyen ctc ON ctc.ma_quan_he = bb.ma_quan_he
                WHERE (bb.ma_nguoi_dung_a = %s OR bb.ma_nguoi_dung_b = %s)
                  AND bb.trang_thai = 'Đang hoạt động'
                  AND nd.trang_thai_tai_khoan = 'Hoạt động'
                  AND NOT EXISTS (
                      SELECT 1 FROM chan ch
                      WHERE ch.ngay_bo_chan IS NULL
                        AND ((ch.ma_nguoi_chan = %s AND ch.ma_nguoi_bi_chan = nd.ma_nguoi_dung)
                          OR (ch.ma_nguoi_chan = nd.ma_nguoi_dung AND ch.ma_nguoi_bi_chan = %s))
                  )
                ORDER BY nd.ten_hien_thi NULLS LAST, bb.ngay_ket_ban DESC;
                """,
                (user_id, user_id, user_id, user_id, user_id),
            )
            return [dict(r) for r in cur.fetchall()]

    @staticmethod
    def unfriend(current_user_id: int, friend_user_id: int) -> bool:
        id_a, id_b = _pair_ids(current_user_id, friend_user_id)
        with db_cursor(commit=True) as cur:
            cur.execute(
                """
                UPDATE ban_be
                SET trang_thai = 'Đã hủy', ngay_huy = CURRENT_TIMESTAMP
                WHERE ma_nguoi_dung_a = %s AND ma_nguoi_dung_b = %s
                  AND trang_thai = 'Đang hoạt động'
                RETURNING ma_quan_he;
                """,
                (id_a, id_b),
            )
            return cur.fetchone() is not None


class ChatModel:
    """KN-04-01..02: 1-1 friend chat, reactions, read receipts, and pagination."""

    @staticmethod
    def get_conversations(user_id: int) -> list[dict[str, Any]]:
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT ctc.ma_cuoc_tro_chuyen, bb.ma_quan_he,
                       nd.ma_nguoi_dung AS friend_id, nd.ten_hien_thi AS friend_name,
                       nd.ma_trinh_do,
                       CASE WHEN COALESCE(cd.hien_anh_dai_dien, FALSE) THEN nd.anh_dai_dien ELSE NULL END AS anh_dai_dien,
                       COALESCE(cd.hien_trang_thai_truc_tuyen, FALSE) AS cho_phep_hien_online,
                       last_msg.noi_dung AS last_message,
                       last_msg.loai_tin_nhan AS last_message_type,
                       last_msg.da_thu_hoi AS last_message_recalled,
                       last_msg.ngay_gui AS last_message_at,
                       (
                           SELECT COUNT(*) FROM tin_nhan tn_u
                           WHERE tn_u.ma_cuoc_tro_chuyen = ctc.ma_cuoc_tro_chuyen
                             AND tn_u.ma_nguoi_gui <> %s
                             AND tn_u.thoi_diem_xem IS NULL
                             AND tn_u.da_thu_hoi = FALSE
                       ) AS unread_count
                FROM ban_be bb
                JOIN cuoc_tro_chuyen ctc ON ctc.ma_quan_he = bb.ma_quan_he
                JOIN nguoi_dung nd ON nd.ma_nguoi_dung = (
                    CASE WHEN bb.ma_nguoi_dung_a = %s THEN bb.ma_nguoi_dung_b ELSE bb.ma_nguoi_dung_a END
                )
                LEFT JOIN cai_dat_rieng_tu cd ON cd.ma_nguoi_dung = nd.ma_nguoi_dung
                LEFT JOIN LATERAL (
                    SELECT tn.noi_dung, tn.loai_tin_nhan, tn.da_thu_hoi, tn.ngay_gui
                    FROM tin_nhan tn
                    WHERE tn.ma_cuoc_tro_chuyen = ctc.ma_cuoc_tro_chuyen
                    ORDER BY tn.ngay_gui DESC, tn.ma_tin_nhan DESC
                    LIMIT 1
                ) last_msg ON TRUE
                WHERE (bb.ma_nguoi_dung_a = %s OR bb.ma_nguoi_dung_b = %s)
                  AND bb.trang_thai = 'Đang hoạt động'
                  AND nd.trang_thai_tai_khoan = 'Hoạt động'
                  AND NOT EXISTS (
                      SELECT 1 FROM chan ch
                      WHERE ch.ngay_bo_chan IS NULL
                        AND ((ch.ma_nguoi_chan = %s AND ch.ma_nguoi_bi_chan = nd.ma_nguoi_dung)
                          OR (ch.ma_nguoi_chan = nd.ma_nguoi_dung AND ch.ma_nguoi_bi_chan = %s))
                  )
                ORDER BY COALESCE(last_msg.ngay_gui, bb.ngay_ket_ban) DESC;
                """,
                (user_id, user_id, user_id, user_id, user_id, user_id),
            )
            return [dict(r) for r in cur.fetchall()]

    @staticmethod
    def get_conversation_partner(conversation_id: int, current_user_id: int) -> Optional[dict[str, Any]]:
        """Validate user belongs to active, unblocked friend conversation and return partner info."""
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT ctc.ma_cuoc_tro_chuyen, bb.ma_quan_he, bb.trang_thai AS trang_thai_ban_be,
                       bb.ma_nguoi_dung_a, bb.ma_nguoi_dung_b
                FROM cuoc_tro_chuyen ctc
                JOIN ban_be bb ON bb.ma_quan_he = ctc.ma_quan_he
                WHERE ctc.ma_cuoc_tro_chuyen = %s;
                """,
                (conversation_id,),
            )
            row = cur.fetchone()
            if not row:
                return None
            if current_user_id not in (row["ma_nguoi_dung_a"], row["ma_nguoi_dung_b"]):
                return None
            if row["trang_thai_ban_be"] != "Đang hoạt động":
                return None

            partner_id = (
                row["ma_nguoi_dung_b"]
                if row["ma_nguoi_dung_a"] == current_user_id
                else row["ma_nguoi_dung_a"]
            )
            if SocialBlockHelper.is_blocked_between(current_user_id, partner_id):
                return None

            cur.execute(
                """
                SELECT nd.ma_nguoi_dung, nd.ten_hien_thi, nd.ma_trinh_do, nd.trang_thai_tai_khoan,
                       CASE WHEN COALESCE(cd.hien_anh_dai_dien, FALSE) THEN nd.anh_dai_dien ELSE NULL END AS anh_dai_dien,
                       COALESCE(cd.hien_trang_thai_truc_tuyen, FALSE) AS cho_phep_hien_online
                FROM nguoi_dung nd
                LEFT JOIN cai_dat_rieng_tu cd ON cd.ma_nguoi_dung = nd.ma_nguoi_dung
                WHERE nd.ma_nguoi_dung = %s;
                """,
                (partner_id,),
            )
            partner = cur.fetchone()
            if not partner or partner["trang_thai_tai_khoan"] != "Hoạt động":
                return None

            res = dict(partner)
            res["ma_cuoc_tro_chuyen"] = conversation_id
            return res

    @staticmethod
    def get_messages(
        conversation_id: int,
        current_user_id: int,
        before_id: Optional[int] = None,
        limit: int = 30,
    ) -> dict[str, Any]:
        partner = ChatModel.get_conversation_partner(conversation_id, current_user_id)
        if not partner:
            raise PermissionError("Bạn không có quyền truy cập cuộc trò chuyện này hoặc hai bạn không còn là bạn bè.")

        limit = max(1, min(limit, 100))
        with db_cursor() as cur:
            if before_id:
                cur.execute(
                    """
                    SELECT tn.ma_tin_nhan, tn.ma_cuoc_tro_chuyen, tn.ma_nguoi_gui,
                           tn.loai_tin_nhan, tn.noi_dung, tn.duong_dan_tep,
                           tn.da_thu_hoi, tn.thoi_diem_xem, tn.ngay_gui,
                           nd.ten_hien_thi AS sender_name
                    FROM tin_nhan tn
                    JOIN nguoi_dung nd ON nd.ma_nguoi_dung = tn.ma_nguoi_gui
                    WHERE tn.ma_cuoc_tro_chuyen = %s AND tn.ma_tin_nhan < %s
                    ORDER BY tn.ma_tin_nhan DESC
                    LIMIT %s;
                    """,
                    (conversation_id, before_id, limit + 1),
                )
            else:
                cur.execute(
                    """
                    SELECT tn.ma_tin_nhan, tn.ma_cuoc_tro_chuyen, tn.ma_nguoi_gui,
                           tn.loai_tin_nhan, tn.noi_dung, tn.duong_dan_tep,
                           tn.da_thu_hoi, tn.thoi_diem_xem, tn.ngay_gui,
                           nd.ten_hien_thi AS sender_name
                    FROM tin_nhan tn
                    JOIN nguoi_dung nd ON nd.ma_nguoi_dung = tn.ma_nguoi_gui
                    WHERE tn.ma_cuoc_tro_chuyen = %s
                    ORDER BY tn.ma_tin_nhan DESC
                    LIMIT %s;
                    """,
                    (conversation_id, limit + 1),
                )
            rows = [dict(r) for r in cur.fetchall()]
            has_more = len(rows) > limit
            rows = rows[:limit]
            rows.reverse()

            msg_ids = [r["ma_tin_nhan"] for r in rows]
            reactions_map: dict[int, list[dict[str, Any]]] = {mid: [] for mid in msg_ids}
            if msg_ids:
                cur.execute(
                    """
                    SELECT ma_tin_nhan, ma_nguoi_dung, bieu_tuong_cam_xuc
                    FROM phan_ung
                    WHERE ma_tin_nhan = ANY(%s);
                    """,
                    (msg_ids,),
                )
                for react in cur.fetchall():
                    reactions_map[react["ma_tin_nhan"]].append(dict(react))

            for r in rows:
                if r["da_thu_hoi"]:
                    r["noi_dung"] = "Tin nhắn đã được thu hồi"
                    r["duong_dan_tep"] = None
                r["reactions"] = reactions_map.get(r["ma_tin_nhan"], [])

            return {
                "messages": rows,
                "has_more": has_more,
                "partner": partner,
            }

    @staticmethod
    def send_message(
        conversation_id: int,
        sender_id: int,
        loai_tin_nhan: str = "Văn bản",
        noi_dung: Optional[str] = None,
        duong_dan_tep: Optional[str] = None,
    ) -> dict[str, Any]:
        partner = ChatModel.get_conversation_partner(conversation_id, sender_id)
        if not partner:
            raise PermissionError("Chỉ có thể nhắn tin khi hai người đang là bạn bè và không bị chặn.")

        if loai_tin_nhan not in ("Văn bản", "Ảnh", "Âm thanh", "Video", "Tài liệu"):
            raise ValueError("Loại tin nhắn không hợp lệ.")

        text = noi_dung.strip() if noi_dung else None
        if loai_tin_nhan == "Văn bản" and not text:
            raise ValueError("Nội dung tin nhắn không được để trống.")
        if loai_tin_nhan != "Văn bản" and not duong_dan_tep:
            raise ValueError("Thiếu đường dẫn tệp đính kèm.")

        with db_cursor(commit=True) as cur:
            cur.execute(
                """
                INSERT INTO tin_nhan (ma_cuoc_tro_chuyen, ma_nguoi_gui, loai_tin_nhan, noi_dung, duong_dan_tep)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING ma_tin_nhan, ma_cuoc_tro_chuyen, ma_nguoi_gui, loai_tin_nhan,
                          noi_dung, duong_dan_tep, da_thu_hoi, thoi_diem_xem, ngay_gui;
                """,
                (conversation_id, sender_id, loai_tin_nhan, text, duong_dan_tep),
            )
            msg = dict(cur.fetchone())

            cur.execute("SELECT ten_hien_thi FROM nguoi_dung WHERE ma_nguoi_dung = %s;", (sender_id,))
            sender = cur.fetchone()
            msg["sender_name"] = (sender["ten_hien_thi"] if sender else None) or f"Người dùng #{sender_id}"
            msg["reactions"] = []
            msg["receiver_id"] = partner["ma_nguoi_dung"]
            return msg

    @staticmethod
    def mark_as_seen(conversation_id: int, viewer_id: int) -> list[int]:
        partner = ChatModel.get_conversation_partner(conversation_id, viewer_id)
        if not partner:
            return []
        with db_cursor(commit=True) as cur:
            cur.execute(
                """
                UPDATE tin_nhan
                SET thoi_diem_xem = CURRENT_TIMESTAMP
                WHERE ma_cuoc_tro_chuyen = %s
                  AND ma_nguoi_gui <> %s
                  AND thoi_diem_xem IS NULL
                RETURNING ma_tin_nhan;
                """,
                (conversation_id, viewer_id),
            )
            return [r["ma_tin_nhan"] for r in cur.fetchall()]

    @staticmethod
    def toggle_reaction(message_id: int, user_id: int, emoji: str) -> list[dict[str, Any]]:
        emoji = emoji.strip()[:16]
        if not emoji:
            raise ValueError("Biểu tượng cảm xúc không hợp lệ.")
        with db_cursor(commit=True) as cur:
            cur.execute(
                "SELECT ma_cuoc_tro_chuyen, da_thu_hoi FROM tin_nhan WHERE ma_tin_nhan = %s;",
                (message_id,),
            )
            msg = cur.fetchone()
            if not msg or msg["da_thu_hoi"]:
                raise ValueError("Tin nhắn không tồn tại hoặc đã thu hồi.")
            if not ChatModel.get_conversation_partner(msg["ma_cuoc_tro_chuyen"], user_id):
                raise PermissionError("Bạn không có quyền thả cảm xúc trong cuộc trò chuyện này.")

            cur.execute(
                "SELECT bieu_tuong_cam_xuc FROM phan_ung WHERE ma_tin_nhan = %s AND ma_nguoi_dung = %s;",
                (message_id, user_id),
            )
            existing = cur.fetchone()
            if existing and existing["bieu_tuong_cam_xuc"] == emoji:
                cur.execute(
                    "DELETE FROM phan_ung WHERE ma_tin_nhan = %s AND ma_nguoi_dung = %s;",
                    (message_id, user_id),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO phan_ung (ma_tin_nhan, ma_nguoi_dung, bieu_tuong_cam_xuc)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (ma_tin_nhan, ma_nguoi_dung) DO UPDATE SET
                        bieu_tuong_cam_xuc = EXCLUDED.bieu_tuong_cam_xuc;
                    """,
                    (message_id, user_id, emoji),
                )

            cur.execute(
                "SELECT ma_tin_nhan, ma_nguoi_dung, bieu_tuong_cam_xuc FROM phan_ung WHERE ma_tin_nhan = %s;",
                (message_id,),
            )
            return [dict(r) for r in cur.fetchall()]


class LearnerSearchModel:
    """KN-05-01: Search learners by name or ID and view privacy-filtered profile."""

    @staticmethod
    def search_learners(current_user_id: int, query: str, limit: int = 20) -> list[dict[str, Any]]:
        keyword = (query or "").strip()
        if not keyword:
            return []

        numeric_id = int(keyword) if keyword.isdigit() else -1
        like_pattern = f"%{keyword}%"

        with db_cursor() as cur:
            cur.execute(
                """
                SELECT nd.ma_nguoi_dung, nd.ten_hien_thi, nd.ma_trinh_do, td.ten_trinh_do,
                       mt.ten_muc_tieu,
                       CASE WHEN COALESCE(cd.hien_anh_dai_dien, FALSE) THEN nd.anh_dai_dien ELSE NULL END AS anh_dai_dien,
                       CASE WHEN COALESCE(cd.hien_quoc_gia, FALSE) THEN nd.ma_quoc_gia ELSE NULL END AS ma_quoc_gia,
                       COALESCE(cd.hien_trang_thai_truc_tuyen, FALSE) AS cho_phep_hien_online
                FROM nguoi_dung nd
                LEFT JOIN trinh_do td ON td.ma_trinh_do = nd.ma_trinh_do
                LEFT JOIN muc_tieu mt ON mt.ma_muc_tieu = nd.ma_muc_tieu
                LEFT JOIN cai_dat_rieng_tu cd ON cd.ma_nguoi_dung = nd.ma_nguoi_dung
                WHERE nd.trang_thai_tai_khoan = 'Hoạt động'
                  AND nd.ma_nguoi_dung <> %s
                  AND (nd.ma_nguoi_dung = %s OR nd.ten_hien_thi ILIKE %s)
                  AND NOT EXISTS (
                      SELECT 1 FROM chan ch
                      WHERE ch.ngay_bo_chan IS NULL
                        AND ((ch.ma_nguoi_chan = %s AND ch.ma_nguoi_bi_chan = nd.ma_nguoi_dung)
                          OR (ch.ma_nguoi_chan = nd.ma_nguoi_dung AND ch.ma_nguoi_bi_chan = %s))
                  )
                ORDER BY (nd.ma_nguoi_dung = %s) DESC, nd.ten_hien_thi NULLS LAST
                LIMIT %s;
                """,
                (current_user_id, numeric_id, like_pattern, current_user_id, current_user_id, numeric_id, limit),
            )
            results = [dict(r) for r in cur.fetchall()]

            for r in results:
                r["relationship"] = LearnerSearchModel._get_relationship_state(current_user_id, r["ma_nguoi_dung"])
            return results

    @staticmethod
    def _get_relationship_state(current_user_id: int, target_id: int) -> str:
        if FriendModel.are_friends(current_user_id, target_id):
            return "friend"
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT ma_nguoi_gui FROM yeu_cau_ket_ban
                WHERE trang_thai = 'Chờ phản hồi'
                  AND ((ma_nguoi_gui = %s AND ma_nguoi_nhan = %s)
                    OR (ma_nguoi_gui = %s AND ma_nguoi_nhan = %s))
                LIMIT 1;
                """,
                (current_user_id, target_id, target_id, current_user_id),
            )
            row = cur.fetchone()
            if not row:
                return "none"
            return "outgoing_request" if row["ma_nguoi_gui"] == current_user_id else "incoming_request"

    @staticmethod
    def get_public_profile(current_user_id: int, target_user_id: int) -> Optional[dict[str, Any]]:
        if current_user_id != target_user_id and SocialBlockHelper.is_blocked_between(current_user_id, target_user_id):
            return None

        with db_cursor() as cur:
            cur.execute(
                """
                SELECT nd.ma_nguoi_dung, nd.ten_hien_thi, nd.ngay_sinh, nd.ma_trinh_do,
                       td.ten_trinh_do, mt.ten_muc_tieu, nd.ma_quoc_gia,
                       nd.anh_dai_dien, nd.gioi_thieu, nd.trang_thai_tai_khoan,
                       COALESCE(cd.hien_anh_dai_dien, FALSE) AS hien_anh_dai_dien,
                       COALESCE(cd.hien_gioi_thieu, FALSE) AS hien_gioi_thieu,
                       COALESCE(cd.hien_quoc_gia, FALSE) AS hien_quoc_gia,
                       COALESCE(cd.hien_nhom_tuoi, TRUE) AS hien_nhom_tuoi,
                       COALESCE(cd.hien_chu_de, TRUE) AS hien_chu_de,
                       COALESCE(cd.hien_trang_thai_truc_tuyen, FALSE) AS hien_trang_thai_truc_tuyen
                FROM nguoi_dung nd
                LEFT JOIN trinh_do td ON td.ma_trinh_do = nd.ma_trinh_do
                LEFT JOIN muc_tieu mt ON mt.ma_muc_tieu = nd.ma_muc_tieu
                LEFT JOIN cai_dat_rieng_tu cd ON cd.ma_nguoi_dung = nd.ma_nguoi_dung
                WHERE nd.ma_nguoi_dung = %s
                  AND nd.trang_thai_tai_khoan = 'Hoạt động';
                """,
                (target_user_id,),
            )
            row = cur.fetchone()
            if not row:
                return None

            is_self = current_user_id == target_user_id
            age_group = None
            if is_self or row["hien_nhom_tuoi"]:
                age = _compute_age(row["ngay_sinh"])
                if age is not None:
                    cur.execute(
                        """
                        SELECT ten_nhom FROM nhom_tuoi
                        WHERE trang_thai = 'Hiện'
                          AND tu_tuoi <= %s AND (den_tuoi IS NULL OR den_tuoi >= %s)
                        ORDER BY tu_tuoi LIMIT 1;
                        """,
                        (age, age),
                    )
                    ag = cur.fetchone()
                    age_group = ag["ten_nhom"] if ag else None

            topics: list[dict[str, Any]] = []
            if is_self or row["hien_chu_de"]:
                cur.execute(
                    """
                    SELECT cd.ma_chu_de, cd.ten_tieng_anh, cd.ten_tieng_viet
                    FROM quan_tam qt
                    JOIN chu_de cd ON cd.ma_chu_de = qt.ma_chu_de
                    WHERE qt.ma_nguoi_dung = %s AND cd.trang_thai = 'Hiện'
                    ORDER BY qt.muc_do_uu_tien;
                    """,
                    (target_user_id,),
                )
                topics = [dict(t) for t in cur.fetchall()]

            return {
                "ma_nguoi_dung": row["ma_nguoi_dung"],
                "ten_hien_thi": row["ten_hien_thi"] or f"Người học #{row['ma_nguoi_dung']}",
                "ma_trinh_do": row["ma_trinh_do"],
                "ten_trinh_do": row["ten_trinh_do"],
                "ten_muc_tieu": row["ten_muc_tieu"],
                "anh_dai_dien": row["anh_dai_dien"] if (is_self or row["hien_anh_dai_dien"]) else None,
                "gioi_thieu": row["gioi_thieu"] if (is_self or row["hien_gioi_thieu"]) else None,
                "ma_quoc_gia": row["ma_quoc_gia"] if (is_self or row["hien_quoc_gia"]) else None,
                "nhom_tuoi": age_group,
                "chu_de": topics,
                "cho_phep_hien_online": bool(is_self or row["hien_trang_thai_truc_tuyen"]),
                "relationship": "self" if is_self else LearnerSearchModel._get_relationship_state(current_user_id, target_user_id),
            }

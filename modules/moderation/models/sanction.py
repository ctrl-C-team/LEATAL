from datetime import datetime, timezone
from psycopg2.extras import RealDictCursor
from core.database import get_db_connection


class ModerationSanctionModel:
    """[MOD-06][KD-04-01][KD-04-02][KD-06-01] Xu ly CSDL: Quan ly che tai, nhat ky kiem duyet va duyet khoa vinh vien."""

    VALID_MEASURES = (
        "Nhắc nhở",
        "Cảnh cáo",
        "Hạn chế ghép",
        "Tạm khóa",
        "Đề xuất khóa vĩnh viễn",
        "Khóa vĩnh viễn",
        "Mở khóa",
        "Gỡ hạn chế",
        "Bác báo cáo",
        "Gỡ chế tài",
    )

    MANUAL_MEASURES = (
        "Nhắc nhở",
        "Cảnh cáo",
        "Hạn chế ghép",
        "Tạm khóa",
        "Đề xuất khóa vĩnh viễn",
        "Khóa vĩnh viễn",
    )

    FALLBACK_MEASURES = (
        "Gỡ chế tài",
        "Bác báo cáo",
        "Nhắc nhở",
        "Cảnh cáo",
        "Hạn chế ghép",
        "Tạm khóa",
    )

    LIFTABLE_MEASURES = (
        "Nhắc nhở",
        "Cảnh cáo",
        "Hạn chế ghép",
        "Tạm khóa",
        "Khóa vĩnh viễn",
    )

    LIFT_MEASURES = (
        "Mở khóa",
        "Gỡ hạn chế",
        "Gỡ chế tài",
    )

    MEASURES_REQUIRING_EXPIRY = (
        "Hạn chế ghép",
        "Tạm khóa",
    )

    MEASURES_REVOKING_SESSIONS = (
        "Tạm khóa",
        "Khóa vĩnh viễn",
    )

    @staticmethod
    def _parse_future_expiry(expires_at: str | datetime | None) -> datetime:
        if expires_at is None:
            raise ValueError("Can cung cap ngay_het_han cho bien phap nay.")

        if isinstance(expires_at, datetime):
            dt = expires_at
        elif isinstance(expires_at, str) and expires_at.strip():
            try:
                dt = datetime.fromisoformat(expires_at.strip().replace("Z", "+00:00"))
            except ValueError:
                raise ValueError(
                    "ngay_het_han khong dung dinh dang ISO-8601 (vi du: 2026-12-31T23:59:59)."
                )
        else:
            raise ValueError("ngay_het_han khong hop le.")

        if dt.tzinfo is not None:
            now_utc = datetime.now(timezone.utc)
            if dt.astimezone(timezone.utc) <= now_utc:
                raise ValueError("ngay_het_han phai lon hon thoi diem hien tai.")
            return dt.astimezone(timezone.utc).replace(tzinfo=None)

        if dt <= datetime.now():
            raise ValueError("ngay_het_han phai lon hon thoi diem hien tai.")
        return dt

    @staticmethod
    def _map_lift_measure(original_measure: str) -> str:
        if original_measure in ("Tạm khóa", "Khóa vĩnh viễn"):
            return "Mở khóa"
        if original_measure == "Hạn chế ghép":
            return "Gỡ hạn chế"
        return "Gỡ chế tài"

    @staticmethod
    def get_sanction_logs(
        user_id: int | None = None,
        measure: str | None = None,
        pending_permanent_ban: bool = False,
        active_only: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict]:
        """[MOD-06][KD-06-01] Tra cuu nhat ky kiem duyet, loc che tai dang hieu luc hoac de xuat khoa vinh vien cho duyet."""
        if measure is not None and measure not in ModerationSanctionModel.VALID_MEASURES:
            raise ValueError(f"Bien phap kiem duyet khong hop le: {measure}")

        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                conditions = []
                params: list = []

                if user_id is not None:
                    conditions.append("nk.ma_tai_khoan_bi_xu_ly = %s")
                    params.append(user_id)

                if measure is not None:
                    conditions.append("nk.bien_phap = %s")
                    params.append(measure)

                if pending_permanent_ban:
                    conditions.append("nk.bien_phap = 'Đề xuất khóa vĩnh viễn'")
                    conditions.append(
                        """
                        NOT EXISTS (
                            SELECT 1
                            FROM nhat_ky_kiem_duyet child
                            WHERE child.ma_nhat_ky_lien_quan = nk.ma_nhat_ky
                        )
                        """
                    )

                if active_only:
                    conditions.append(
                        "nk.bien_phap IN ('Hạn chế ghép', 'Tạm khóa', 'Khóa vĩnh viễn')"
                    )
                    conditions.append(
                        "(nk.ngay_het_han IS NULL OR nk.ngay_het_han > CURRENT_TIMESTAMP)"
                    )
                    conditions.append(
                        """
                        NOT EXISTS (
                            SELECT 1
                            FROM nhat_ky_kiem_duyet child
                            WHERE child.ma_nhat_ky_lien_quan = nk.ma_nhat_ky
                        )
                        """
                    )

                where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
                params.extend([limit, offset])

                cur.execute(
                    f"""
                    SELECT
                        nk.ma_nhat_ky,
                        nk.ma_bao_cao,
                        nk.ma_tai_khoan_bi_xu_ly,
                        u.ten_hien_thi AS ten_nguoi_dung,
                        u.email AS email_nguoi_dung,
                        u.trang_thai_tai_khoan,
                        nk.ma_nguoi_xu_ly,
                        qtv.ten_hien_thi AS ten_nguoi_xu_ly,
                        nk.bien_phap,
                        nk.ngay_het_han,
                        nk.ly_do,
                        nk.ma_nhat_ky_lien_quan,
                        nk.ngay_xu_ly,
                        EXISTS (
                            SELECT 1
                            FROM nhat_ky_kiem_duyet child
                            WHERE child.ma_nhat_ky_lien_quan = nk.ma_nhat_ky
                        ) AS da_co_xu_ly_tiep_theo
                    FROM nhat_ky_kiem_duyet nk
                    JOIN nguoi_dung u
                      ON u.ma_nguoi_dung = nk.ma_tai_khoan_bi_xu_ly
                    LEFT JOIN quan_tri_vien qtv
                      ON qtv.ma_quan_tri_vien = nk.ma_nguoi_xu_ly
                    {where_clause}
                    ORDER BY nk.ngay_xu_ly DESC, nk.ma_nhat_ky DESC
                    LIMIT %s OFFSET %s;
                    """,
                    tuple(params),
                )
                return [dict(row) for row in cur.fetchall()]
        finally:
            conn.close()

    @staticmethod
    def get_sanction_detail(log_id: int) -> dict | None:
        """[MOD-06][KD-06-01] Xem chi tiet 1 ban ghi che tai kem ban ghi cha va cac ban ghi xu ly lien quan."""
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        nk.ma_nhat_ky,
                        nk.ma_bao_cao,
                        nk.ma_tai_khoan_bi_xu_ly,
                        u.ten_hien_thi AS ten_nguoi_dung,
                        u.email AS email_nguoi_dung,
                        u.trang_thai_tai_khoan,
                        nk.ma_nguoi_xu_ly,
                        qtv.ten_hien_thi AS ten_nguoi_xu_ly,
                        nk.bien_phap,
                        nk.ngay_het_han,
                        nk.ly_do,
                        nk.ma_nhat_ky_lien_quan,
                        nk.ngay_xu_ly
                    FROM nhat_ky_kiem_duyet nk
                    JOIN nguoi_dung u
                      ON u.ma_nguoi_dung = nk.ma_tai_khoan_bi_xu_ly
                    LEFT JOIN quan_tri_vien qtv
                      ON qtv.ma_quan_tri_vien = nk.ma_nguoi_xu_ly
                    WHERE nk.ma_nhat_ky = %s;
                    """,
                    (log_id,),
                )
                sanction = cur.fetchone()
                if not sanction:
                    return None

                parent_log = None
                if sanction["ma_nhat_ky_lien_quan"] is not None:
                    cur.execute(
                        """
                        SELECT
                            nk.ma_nhat_ky,
                            nk.ma_nguoi_xu_ly,
                            qtv.ten_hien_thi AS ten_nguoi_xu_ly,
                            nk.bien_phap,
                            nk.ngay_het_han,
                            nk.ly_do,
                            nk.ngay_xu_ly
                        FROM nhat_ky_kiem_duyet nk
                        LEFT JOIN quan_tri_vien qtv
                          ON qtv.ma_quan_tri_vien = nk.ma_nguoi_xu_ly
                        WHERE nk.ma_nhat_ky = %s;
                        """,
                        (sanction["ma_nhat_ky_lien_quan"],),
                    )
                    parent_row = cur.fetchone()
                    parent_log = dict(parent_row) if parent_row else None

                cur.execute(
                    """
                    SELECT
                        nk.ma_nhat_ky,
                        nk.ma_nguoi_xu_ly,
                        qtv.ten_hien_thi AS ten_nguoi_xu_ly,
                        nk.bien_phap,
                        nk.ngay_het_han,
                        nk.ly_do,
                        nk.ma_nhat_ky_lien_quan,
                        nk.ngay_xu_ly
                    FROM nhat_ky_kiem_duyet nk
                    LEFT JOIN quan_tri_vien qtv
                      ON qtv.ma_quan_tri_vien = nk.ma_nguoi_xu_ly
                    WHERE nk.ma_nhat_ky_lien_quan = %s
                    ORDER BY nk.ngay_xu_ly ASC, nk.ma_nhat_ky ASC;
                    """,
                    (log_id,),
                )
                related_logs = [dict(row) for row in cur.fetchall()]

                return {
                    "sanction": dict(sanction),
                    "parent_log": parent_log,
                    "related_logs": related_logs,
                }
        finally:
            conn.close()

    @staticmethod
    def create_manual_sanction(
        target_user_id: int,
        admin_id: int,
        is_super_admin: bool,
        measure: str,
        reason: str,
        expires_at: str | datetime | None = None,
    ) -> dict:
        """[MOD-06][KD-04-01] Ap dung che tai chu dong cho tai khoan (khong can qua bao cao vi pham)."""
        if measure not in ModerationSanctionModel.MANUAL_MEASURES:
            raise ValueError(f"Bien phap che tai khong hop le: {measure}")

        if measure == "Khóa vĩnh viễn" and not is_super_admin:
            raise PermissionError(
                "Chi Super Admin moi co quyen ap dung truc tiep 'Khóa vĩnh viễn'. "
                "Kiem duyet vien vui long chon 'Đề xuất khóa vĩnh viễn'."
            )

        clean_reason = (reason or "").strip()
        if not clean_reason or len(clean_reason) > 500:
            raise ValueError("Ly do che tai khong hop le (bat buoc, toi da 500 ky tu).")

        parsed_expiry = None
        if measure in ModerationSanctionModel.MEASURES_REQUIRING_EXPIRY:
            parsed_expiry = ModerationSanctionModel._parse_future_expiry(expires_at)
        elif expires_at is not None:
            raise ValueError(f"Bien phap '{measure}' khong su dung ngay_het_han.")

        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT ma_nguoi_dung, trang_thai_tai_khoan
                    FROM nguoi_dung
                    WHERE ma_nguoi_dung = %s;
                    """,
                    (target_user_id,),
                )
                target_user = cur.fetchone()
                if not target_user:
                    raise LookupError("Khong tim thay tai khoan nguoi dung can xu ly.")

                cur.execute(
                    """
                    INSERT INTO nhat_ky_kiem_duyet (
                        ma_bao_cao,
                        ma_tai_khoan_bi_xu_ly,
                        ma_nguoi_xu_ly,
                        bien_phap,
                        ngay_het_han,
                        ly_do
                    )
                    VALUES (NULL, %s, %s, %s, %s, %s)
                    RETURNING
                        ma_nhat_ky,
                        ma_bao_cao,
                        ma_tai_khoan_bi_xu_ly,
                        ma_nguoi_xu_ly,
                        bien_phap,
                        ngay_het_han,
                        ly_do,
                        ma_nhat_ky_lien_quan,
                        ngay_xu_ly;
                    """,
                    (target_user_id, admin_id, measure, parsed_expiry, clean_reason),
                )
                moderation_log = dict(cur.fetchone())

                revoked_sessions = 0
                if measure in ModerationSanctionModel.MEASURES_REVOKING_SESSIONS:
                    cur.execute(
                        """
                        UPDATE phien_dang_nhap
                        SET thoi_diem_thu_hoi = CURRENT_TIMESTAMP
                        WHERE ma_nguoi_dung = %s
                          AND thoi_diem_thu_hoi IS NULL;
                        """,
                        (target_user_id,),
                    )
                    revoked_sessions = cur.rowcount

            conn.commit()
            return {
                "moderation_log": moderation_log,
                "revoked_sessions": revoked_sessions,
            }
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def review_permanent_ban_proposal(
        proposal_log_id: int,
        admin_id: int,
        is_super_admin: bool,
        approve: bool,
        reason: str,
        fallback_measure: str | None = None,
        expires_at: str | datetime | None = None,
    ) -> dict:
        """
        [MOD-06][KD-04-01] Super Admin phe duyet hoac tu choi 'Đề xuất khóa vĩnh viễn':
        - approve=True: ghi 'Khóa vĩnh viễn' noi ma_nhat_ky_lien_quan va thu hoi toan bo phien dang nhap.
        - approve=False: ghi bien phap thay the (mac dinh 'Gỡ chế tài', hoac ha xuong muc nhe hon).
        """
        if not is_super_admin:
            raise PermissionError(
                "Chi Super Admin moi co quyen phe duyet hoac tu choi de xuat khoa vinh vien."
            )

        clean_reason = (reason or "").strip()
        if not clean_reason or len(clean_reason) > 500:
            raise ValueError("Ly do phe duyet khong hop le (bat buoc, toi da 500 ky tu).")

        if approve:
            if fallback_measure is not None or expires_at is not None:
                raise ValueError(
                    "Khi phe duyet khoa vinh vien khong su dung bien_phap_thay_the hoac ngay_het_han."
                )
            final_measure = "Khóa vĩnh viễn"
            parsed_expiry = None
        else:
            final_measure = fallback_measure or "Gỡ chế tài"
            if final_measure not in ModerationSanctionModel.FALLBACK_MEASURES:
                raise ValueError(f"Bien phap thay the khong hop le: {final_measure}")
            if final_measure in ModerationSanctionModel.MEASURES_REQUIRING_EXPIRY:
                parsed_expiry = ModerationSanctionModel._parse_future_expiry(expires_at)
            elif expires_at is not None:
                raise ValueError(f"Bien phap '{final_measure}' khong su dung ngay_het_han.")
            else:
                parsed_expiry = None

        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        ma_nhat_ky,
                        ma_bao_cao,
                        ma_tai_khoan_bi_xu_ly,
                        ma_nguoi_xu_ly,
                        bien_phap
                    FROM nhat_ky_kiem_duyet
                    WHERE ma_nhat_ky = %s
                    FOR UPDATE;
                    """,
                    (proposal_log_id,),
                )
                proposal = cur.fetchone()
                if not proposal:
                    raise LookupError("Khong tim thay ban ghi de xuat khoa vinh vien.")

                if proposal["bien_phap"] != "Đề xuất khóa vĩnh viễn":
                    raise ValueError(
                        "Ban ghi nay khong phai la 'Đề xuất khóa vĩnh viễn'."
                    )

                cur.execute(
                    """
                    SELECT ma_nhat_ky
                    FROM nhat_ky_kiem_duyet
                    WHERE ma_nhat_ky_lien_quan = %s
                    LIMIT 1;
                    """,
                    (proposal_log_id,),
                )
                if cur.fetchone():
                    raise ValueError("De xuat khoa vinh vien nay da duoc phe duyet truoc do.")

                cur.execute(
                    """
                    INSERT INTO nhat_ky_kiem_duyet (
                        ma_bao_cao,
                        ma_tai_khoan_bi_xu_ly,
                        ma_nguoi_xu_ly,
                        bien_phap,
                        ngay_het_han,
                        ly_do,
                        ma_nhat_ky_lien_quan
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    RETURNING
                        ma_nhat_ky,
                        ma_bao_cao,
                        ma_tai_khoan_bi_xu_ly,
                        ma_nguoi_xu_ly,
                        bien_phap,
                        ngay_het_han,
                        ly_do,
                        ma_nhat_ky_lien_quan,
                        ngay_xu_ly;
                    """,
                    (
                        proposal["ma_bao_cao"],
                        proposal["ma_tai_khoan_bi_xu_ly"],
                        admin_id,
                        final_measure,
                        parsed_expiry,
                        clean_reason,
                        proposal_log_id,
                    ),
                )
                moderation_log = dict(cur.fetchone())

                revoked_sessions = 0
                if final_measure in ModerationSanctionModel.MEASURES_REVOKING_SESSIONS:
                    cur.execute(
                        """
                        UPDATE phien_dang_nhap
                        SET thoi_diem_thu_hoi = CURRENT_TIMESTAMP
                        WHERE ma_nguoi_dung = %s
                          AND thoi_diem_thu_hoi IS NULL;
                        """,
                        (proposal["ma_tai_khoan_bi_xu_ly"],),
                    )
                    revoked_sessions = cur.rowcount

            conn.commit()
            return {
                "proposal_log_id": proposal_log_id,
                "approved": approve,
                "moderation_log": moderation_log,
                "revoked_sessions": revoked_sessions,
            }
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def lift_sanction(
        log_id: int,
        admin_id: int,
        is_super_admin: bool,
        reason: str,
    ) -> dict:
        """[MOD-06][KD-04-02] Chu dong mo khoa / go han che / go che tai cho 1 ban ghi che tai."""
        clean_reason = (reason or "").strip()
        if not clean_reason or len(clean_reason) > 500:
            raise ValueError("Ly do go che tai khong hop le (bat buoc, toi da 500 ky tu).")

        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        ma_nhat_ky,
                        ma_bao_cao,
                        ma_tai_khoan_bi_xu_ly,
                        bien_phap
                    FROM nhat_ky_kiem_duyet
                    WHERE ma_nhat_ky = %s
                    FOR UPDATE;
                    """,
                    (log_id,),
                )
                original = cur.fetchone()
                if not original:
                    raise LookupError("Khong tim thay ban ghi che tai.")

                original_measure = original["bien_phap"]
                if original_measure not in ModerationSanctionModel.LIFTABLE_MEASURES:
                    raise ValueError(
                        f"Khong the go che tai doi voi ban ghi loai '{original_measure}'."
                    )

                if original_measure == "Khóa vĩnh viễn" and not is_super_admin:
                    raise PermissionError(
                        "Chi Super Admin moi co quyen mo khoa tai khoan bi 'Khóa vĩnh viễn'."
                    )

                cur.execute(
                    """
                    SELECT ma_nhat_ky
                    FROM nhat_ky_kiem_duyet
                    WHERE ma_nhat_ky_lien_quan = %s
                      AND bien_phap IN ('Mở khóa', 'Gỡ hạn chế', 'Gỡ chế tài')
                    LIMIT 1;
                    """,
                    (log_id,),
                )
                if cur.fetchone():
                    raise ValueError("Che tai nay da duoc go truoc do.")

                lift_measure = ModerationSanctionModel._map_lift_measure(original_measure)

                cur.execute(
                    """
                    INSERT INTO nhat_ky_kiem_duyet (
                        ma_bao_cao,
                        ma_tai_khoan_bi_xu_ly,
                        ma_nguoi_xu_ly,
                        bien_phap,
                        ngay_het_han,
                        ly_do,
                        ma_nhat_ky_lien_quan
                    )
                    VALUES (%s, %s, %s, %s, NULL, %s, %s)
                    RETURNING
                        ma_nhat_ky,
                        ma_bao_cao,
                        ma_tai_khoan_bi_xu_ly,
                        ma_nguoi_xu_ly,
                        bien_phap,
                        ngay_het_han,
                        ly_do,
                        ma_nhat_ky_lien_quan,
                        ngay_xu_ly;
                    """,
                    (
                        original["ma_bao_cao"],
                        original["ma_tai_khoan_bi_xu_ly"],
                        admin_id,
                        lift_measure,
                        clean_reason,
                        log_id,
                    ),
                )
                moderation_log = dict(cur.fetchone())

            conn.commit()
            return {
                "original_log_id": log_id,
                "original_measure": original_measure,
                "moderation_log": moderation_log,
            }
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def get_expired_pending_sanctions(limit: int = 100) -> dict:
        """[MOD-06][KD-04-02] Tra cuu danh sach che tai co thoi han (Tam khoa, Han che ghep) da het han nhung chua mo khoa."""
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT COUNT(*) AS total_count
                    FROM nhat_ky_kiem_duyet nk
                    WHERE nk.bien_phap IN ('Tạm khóa', 'Hạn chế ghép')
                      AND nk.ngay_het_han IS NOT NULL
                      AND nk.ngay_het_han <= CURRENT_TIMESTAMP
                      AND NOT EXISTS (
                          SELECT 1
                          FROM nhat_ky_kiem_duyet lift
                          WHERE lift.ma_nhat_ky_lien_quan = nk.ma_nhat_ky
                            AND lift.bien_phap IN ('Mở khóa', 'Gỡ hạn chế', 'Gỡ chế tài')
                      );
                    """
                )
                total_count = int(cur.fetchone()["total_count"] or 0)

                cur.execute(
                    """
                    SELECT
                        nk.ma_nhat_ky,
                        nk.ma_bao_cao,
                        nk.ma_tai_khoan_bi_xu_ly,
                        u.ten_hien_thi AS ten_nguoi_dung,
                        u.email AS email_nguoi_dung,
                        u.trang_thai_tai_khoan,
                        nk.bien_phap,
                        nk.ly_do,
                        nk.ngay_xu_ly,
                        nk.ngay_het_han,
                        ROUND(
                            EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - nk.ngay_het_han)) / 3600.0,
                            2
                        ) AS so_gio_qua_han
                    FROM nhat_ky_kiem_duyet nk
                    JOIN nguoi_dung u
                      ON u.ma_nguoi_dung = nk.ma_tai_khoan_bi_xu_ly
                    WHERE nk.bien_phap IN ('Tạm khóa', 'Hạn chế ghép')
                      AND nk.ngay_het_han IS NOT NULL
                      AND nk.ngay_het_han <= CURRENT_TIMESTAMP
                      AND NOT EXISTS (
                          SELECT 1
                          FROM nhat_ky_kiem_duyet lift
                          WHERE lift.ma_nhat_ky_lien_quan = nk.ma_nhat_ky
                            AND lift.bien_phap IN ('Mở khóa', 'Gỡ hạn chế', 'Gỡ chế tài')
                      )
                    ORDER BY nk.ngay_het_han ASC, nk.ma_nhat_ky ASC
                    LIMIT %s;
                    """,
                    (limit,),
                )
                items = []
                for row in cur.fetchall():
                    item = dict(row)
                    if item["so_gio_qua_han"] is not None:
                        item["so_gio_qua_han"] = float(item["so_gio_qua_han"])
                    items.append(item)

                return {
                    "items": items,
                    "total_pending": total_count,
                    "limit": limit,
                }
        finally:
            conn.close()

    @staticmethod
    def auto_unlock_expired_sanctions(limit: int = 100) -> dict:
        """[MOD-06][KD-04-02] Tu dong mo khoa / go han che cac ban ghi Tam khoa va Han che ghep da het han."""
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        nk.ma_nhat_ky,
                        nk.ma_bao_cao,
                        nk.ma_tai_khoan_bi_xu_ly,
                        nk.bien_phap,
                        nk.ngay_het_han
                    FROM nhat_ky_kiem_duyet nk
                    WHERE nk.bien_phap IN ('Tạm khóa', 'Hạn chế ghép')
                      AND nk.ngay_het_han IS NOT NULL
                      AND nk.ngay_het_han <= CURRENT_TIMESTAMP
                      AND NOT EXISTS (
                          SELECT 1
                          FROM nhat_ky_kiem_duyet lift
                          WHERE lift.ma_nhat_ky_lien_quan = nk.ma_nhat_ky
                            AND lift.bien_phap IN ('Mở khóa', 'Gỡ hạn chế', 'Gỡ chế tài')
                      )
                    ORDER BY nk.ngay_het_han ASC, nk.ma_nhat_ky ASC
                    LIMIT %s
                    FOR UPDATE SKIP LOCKED;
                    """,
                    (limit,),
                )
                expired_rows = cur.fetchall()

                released_logs = []
                for row in expired_rows:
                    original_measure = row["bien_phap"]
                    lift_measure = ModerationSanctionModel._map_lift_measure(original_measure)
                    auto_reason = (
                        f"Hệ thống tự động {lift_measure.lower()} do chế tài '{original_measure}' "
                        f"(nhật ký #{row['ma_nhat_ky']}) đã hết thời hạn."
                    )

                    cur.execute(
                        """
                        INSERT INTO nhat_ky_kiem_duyet (
                            ma_bao_cao,
                            ma_tai_khoan_bi_xu_ly,
                            ma_nguoi_xu_ly,
                            bien_phap,
                            ngay_het_han,
                            ly_do,
                            ma_nhat_ky_lien_quan
                        )
                        VALUES (%s, %s, NULL, %s, NULL, %s, %s)
                        RETURNING
                            ma_nhat_ky,
                            ma_bao_cao,
                            ma_tai_khoan_bi_xu_ly,
                            ma_nguoi_xu_ly,
                            bien_phap,
                            ngay_het_han,
                            ly_do,
                            ma_nhat_ky_lien_quan,
                            ngay_xu_ly;
                        """,
                        (
                            row["ma_bao_cao"],
                            row["ma_tai_khoan_bi_xu_ly"],
                            lift_measure,
                            auto_reason,
                            row["ma_nhat_ky"],
                        ),
                    )
                    log_row = dict(cur.fetchone())
                    log_row["original_measure"] = original_measure
                    released_logs.append(log_row)

            conn.commit()
            return {
                "total_released": len(released_logs),
                "released_logs": released_logs,
            }
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

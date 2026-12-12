from datetime import datetime, timezone
from psycopg2.extras import RealDictCursor
from core.database import get_db_connection


class ModerationAppealModel:
    """[MOD-06][KD-05-01] Xu ly CSDL: Hang doi khieu nai che tai, xem chi tiet va ra quyet dinh."""

    VALID_STATUSES = (
        "Chờ xử lý",
        "Đã xử lý",
    )

    VALID_DECISIONS = (
        "Giữ nguyên",
        "Giảm nhẹ",
        "Gỡ phạt",
    )

    REDUCED_MEASURES = (
        "Nhắc nhở",
        "Cảnh cáo",
        "Hạn chế ghép",
        "Tạm khóa",
    )

    MEASURES_REQUIRING_EXPIRY = (
        "Hạn chế ghép",
        "Tạm khóa",
    )

    MEASURE_SEVERITY_RANK = {
        "Nhắc nhở": 1,
        "Cảnh cáo": 2,
        "Hạn chế ghép": 3,
        "Tạm khóa": 4,
        "Khóa vĩnh viễn": 5,
    }

    @staticmethod
    def _parse_future_expiry(expires_at: str | datetime | None) -> datetime:
        if expires_at is None:
            raise ValueError("Can cung cap ngay_het_han cho bien phap giam nhe nay.")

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
    def get_appeal_queue(
        status: str | None = None,
        decision: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict]:
        """[MOD-06][KD-05-01] Lay hang doi khieu nai che tai, uu tien don Cho xu ly va che tai nang truoc."""
        if status is not None and status not in ModerationAppealModel.VALID_STATUSES:
            raise ValueError(f"Trang thai khieu nai khong hop le: {status}")
        if decision is not None and decision not in ModerationAppealModel.VALID_DECISIONS:
            raise ValueError(f"Quyet dinh khieu nai khong hop le: {decision}")

        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                conditions = []
                params: list = []

                if status is not None:
                    conditions.append("kn.trang_thai = %s")
                    params.append(status)
                if decision is not None:
                    conditions.append("kn.quyet_dinh = %s")
                    params.append(decision)

                where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
                params.extend([limit, offset])

                cur.execute(
                    f"""
                    SELECT
                        kn.ma_khieu_nai,
                        kn.ma_nhat_ky_bi_khieu_nai,
                        kn.ma_phieu_ho_tro_chuyen_tu,
                        pt.tieu_de AS tieu_de_phieu,
                        pt.trang_thai AS trang_thai_phieu,
                        nk.ma_tai_khoan_bi_xu_ly AS ma_nguoi_dung,
                        u.ten_hien_thi AS ten_nguoi_dung,
                        u.trang_thai_tai_khoan,
                        nk.bien_phap AS bien_phap_bi_khieu_nai,
                        nk.ngay_het_han AS ngay_het_han_goc,
                        nk.ma_nguoi_xu_ly AS ma_quan_tri_vien_ra_che_tai,
                        qtv_orig.ten_hien_thi AS ten_quan_tri_vien_ra_che_tai,
                        kn.noi_dung,
                        kn.trang_thai,
                        kn.ma_quan_tri_vien_xu_ly,
                        qtv_res.ten_hien_thi AS ten_quan_tri_vien_xu_ly,
                        kn.quyet_dinh,
                        kn.ly_do_quyet_dinh,
                        kn.ngay_gui,
                        kn.ngay_xu_ly,
                        (
                            SELECT COUNT(*)
                            FROM tep_dinh_kem tdk
                            WHERE tdk.ma_khieu_nai = kn.ma_khieu_nai
                        ) AS so_tep_dinh_kem
                    FROM khieu_nai kn
                    JOIN nhat_ky_kiem_duyet nk
                      ON nk.ma_nhat_ky = kn.ma_nhat_ky_bi_khieu_nai
                    JOIN phieu_ho_tro pt
                      ON pt.ma_phieu = kn.ma_phieu_ho_tro_chuyen_tu
                    JOIN nguoi_dung u
                      ON u.ma_nguoi_dung = nk.ma_tai_khoan_bi_xu_ly
                    LEFT JOIN quan_tri_vien qtv_orig
                      ON qtv_orig.ma_quan_tri_vien = nk.ma_nguoi_xu_ly
                    LEFT JOIN quan_tri_vien qtv_res
                      ON qtv_res.ma_quan_tri_vien = kn.ma_quan_tri_vien_xu_ly
                    {where_clause}
                    ORDER BY
                        CASE kn.trang_thai
                            WHEN 'Chờ xử lý' THEN 1
                            ELSE 2
                        END ASC,
                        CASE nk.bien_phap
                            WHEN 'Khóa vĩnh viễn' THEN 1
                            WHEN 'Tạm khóa' THEN 2
                            WHEN 'Hạn chế ghép' THEN 3
                            ELSE 4
                        END ASC,
                        kn.ngay_gui ASC
                    LIMIT %s OFFSET %s;
                    """,
                    tuple(params),
                )
                return [dict(row) for row in cur.fetchall()]
        finally:
            conn.close()

    @staticmethod
    def get_appeal_detail(appeal_id: int) -> dict | None:
        """[MOD-06][KD-05-01] Xem chi tiet 1 don khieu nai kem tep dinh kem, che tai goc va lich su trao doi phieu."""
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        kn.ma_khieu_nai,
                        kn.ma_nhat_ky_bi_khieu_nai,
                        kn.ma_phieu_ho_tro_chuyen_tu,
                        pt.tieu_de AS tieu_de_phieu,
                        pt.trang_thai AS trang_thai_phieu,
                        nk.ma_bao_cao,
                        nk.ma_tai_khoan_bi_xu_ly AS ma_nguoi_dung,
                        u.ten_hien_thi AS ten_nguoi_dung,
                        u.email AS email_nguoi_dung,
                        u.trang_thai_tai_khoan,
                        nk.bien_phap AS bien_phap_bi_khieu_nai,
                        nk.ngay_het_han AS ngay_het_han_goc,
                        nk.ly_do AS ly_do_che_tai_goc,
                        nk.ngay_xu_ly AS ngay_ra_che_tai_goc,
                        nk.ma_nguoi_xu_ly AS ma_quan_tri_vien_ra_che_tai,
                        qtv_orig.ten_hien_thi AS ten_quan_tri_vien_ra_che_tai,
                        kn.noi_dung,
                        kn.trang_thai,
                        kn.ma_quan_tri_vien_xu_ly,
                        qtv_res.ten_hien_thi AS ten_quan_tri_vien_xu_ly,
                        kn.quyet_dinh,
                        kn.ly_do_quyet_dinh,
                        kn.ngay_gui,
                        kn.ngay_xu_ly
                    FROM khieu_nai kn
                    JOIN nhat_ky_kiem_duyet nk
                      ON nk.ma_nhat_ky = kn.ma_nhat_ky_bi_khieu_nai
                    JOIN phieu_ho_tro pt
                      ON pt.ma_phieu = kn.ma_phieu_ho_tro_chuyen_tu
                    JOIN nguoi_dung u
                      ON u.ma_nguoi_dung = nk.ma_tai_khoan_bi_xu_ly
                    LEFT JOIN quan_tri_vien qtv_orig
                      ON qtv_orig.ma_quan_tri_vien = nk.ma_nguoi_xu_ly
                    LEFT JOIN quan_tri_vien qtv_res
                      ON qtv_res.ma_quan_tri_vien = kn.ma_quan_tri_vien_xu_ly
                    WHERE kn.ma_khieu_nai = %s;
                    """,
                    (appeal_id,),
                )
                appeal = cur.fetchone()
                if not appeal:
                    return None

                cur.execute(
                    """
                    SELECT
                        ma_tep,
                        ma_khieu_nai,
                        ten_tep,
                        duong_dan_tep,
                        loai_tep,
                        dung_luong_kb
                    FROM tep_dinh_kem
                    WHERE ma_khieu_nai = %s
                    ORDER BY ma_tep ASC;
                    """,
                    (appeal_id,),
                )
                attachments = [dict(row) for row in cur.fetchall()]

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
                    ORDER BY nk.ngay_xu_ly ASC;
                    """,
                    (appeal["ma_nhat_ky_bi_khieu_nai"],),
                )
                related_logs = [dict(row) for row in cur.fetchall()]

                cur.execute(
                    """
                    SELECT
                        td.ma_trao_doi,
                        td.ma_phieu,
                        td.ma_nguoi_dung,
                        u.ten_hien_thi AS ten_nguoi_dung,
                        td.ma_quan_tri_vien,
                        qtv.ten_hien_thi AS ten_quan_tri_vien,
                        td.noi_dung,
                        td.ngay_gui
                    FROM trao_doi_phieu td
                    LEFT JOIN nguoi_dung u
                      ON u.ma_nguoi_dung = td.ma_nguoi_dung
                    LEFT JOIN quan_tri_vien qtv
                      ON qtv.ma_quan_tri_vien = td.ma_quan_tri_vien
                    WHERE td.ma_phieu = %s
                    ORDER BY td.ngay_gui ASC, td.ma_trao_doi ASC;
                    """,
                    (appeal["ma_phieu_ho_tro_chuyen_tu"],),
                )
                ticket_messages = [dict(row) for row in cur.fetchall()]

                return {
                    "appeal": dict(appeal),
                    "attachments": attachments,
                    "related_logs": related_logs,
                    "ticket_messages": ticket_messages,
                }
        finally:
            conn.close()

    @staticmethod
    def resolve_appeal(
        appeal_id: int,
        admin_id: int,
        is_super_admin: bool,
        decision: str,
        decision_reason: str,
        new_measure: str | None = None,
        expires_at: str | datetime | None = None,
    ) -> dict:
        """
        [MOD-06][KD-05-01] Ra quyet dinh giai quyet khieu nai:
        - 'Giữ nguyên': giu che tai goc, khong tao ban ghi moi trong nhat_ky_kiem_duyet.
        - 'Giảm nhẹ': tao ban ghi moi trong nhat_ky_kiem_duyet voi bien_phap nhe hon (hoac rut ngan ngay_het_han)
          noi ma_nhat_ky_lien_quan toi che tai goc.
        - 'Gỡ phạt': tao ban ghi 'Mở khóa' / 'Gỡ hạn chế' / 'Gỡ chế tài' noi ma_nhat_ky_lien_quan.
        - Tu dong ghi phan hoi vao trao_doi_phieu va dong phieu_ho_tro lien ket.
        """
        if decision not in ModerationAppealModel.VALID_DECISIONS:
            raise ValueError(f"Quyet dinh khieu nai khong hop le: {decision}")

        clean_reason = (decision_reason or "").strip()
        if not clean_reason or len(clean_reason) > 500:
            raise ValueError("Ly do quyet dinh khong hop le (bat buoc, toi da 500 ky tu).")

        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        kn.ma_khieu_nai,
                        kn.ma_nhat_ky_bi_khieu_nai,
                        kn.ma_phieu_ho_tro_chuyen_tu,
                        kn.trang_thai,
                        nk.ma_bao_cao,
                        nk.ma_tai_khoan_bi_xu_ly,
                        nk.ma_nguoi_xu_ly AS ma_quan_tri_vien_ra_che_tai,
                        nk.bien_phap AS bien_phap_goc,
                        nk.ngay_het_han AS ngay_het_han_goc
                    FROM khieu_nai kn
                    JOIN nhat_ky_kiem_duyet nk
                      ON nk.ma_nhat_ky = kn.ma_nhat_ky_bi_khieu_nai
                    WHERE kn.ma_khieu_nai = %s
                    FOR UPDATE OF kn;
                    """,
                    (appeal_id,),
                )
                appeal = cur.fetchone()
                if not appeal:
                    raise LookupError("Khong tim thay don khieu nai.")

                if appeal["trang_thai"] != "Chờ xử lý":
                    raise ValueError("Don khieu nai nay da duoc giai quyet truoc do.")

                original_measure = appeal["bien_phap_goc"]

                if (
                    appeal["ma_quan_tri_vien_ra_che_tai"] == admin_id
                    and not is_super_admin
                ):
                    raise PermissionError(
                        "Kiem duyet vien khong the tu giai quyet khieu nai doi voi che tai do chinh minh ban hanh."
                    )

                if (
                    original_measure == "Khóa vĩnh viễn"
                    and decision in ("Giảm nhẹ", "Gỡ phạt")
                    and not is_super_admin
                ):
                    raise PermissionError(
                        "Chi Super Admin moi co quyen giam nhe hoac go che tai 'Khóa vĩnh viễn'."
                    )

                log_measure = None
                parsed_expiry = None

                if decision == "Gỡ phạt":
                    if new_measure is not None or expires_at is not None:
                        raise ValueError(
                            "Quyet dinh 'Gỡ phạt' khong su dung bien_phap_moi hoac ngay_het_han."
                        )
                    log_measure = ModerationAppealModel._map_lift_measure(original_measure)

                elif decision == "Giảm nhẹ":
                    if not new_measure or new_measure not in ModerationAppealModel.REDUCED_MEASURES:
                        raise ValueError(
                            "Quyet dinh 'Giảm nhẹ' can bien_phap_moi hop le "
                            "('Nhắc nhở', 'Cảnh cáo', 'Hạn chế ghép', 'Tạm khóa')."
                        )

                    orig_rank = ModerationAppealModel.MEASURE_SEVERITY_RANK.get(original_measure, 0)
                    new_rank = ModerationAppealModel.MEASURE_SEVERITY_RANK[new_measure]

                    if new_rank > orig_rank:
                        raise ValueError(
                            f"Bien phap giam nhe '{new_measure}' khong duoc nang hon che tai goc '{original_measure}'."
                        )

                    if new_measure in ModerationAppealModel.MEASURES_REQUIRING_EXPIRY:
                        parsed_expiry = ModerationAppealModel._parse_future_expiry(expires_at)
                        if new_rank == orig_rank:
                            orig_exp = appeal["ngay_het_han_goc"]
                            if orig_exp is not None and parsed_expiry >= orig_exp:
                                raise ValueError(
                                    "Khi giu cung muc che tai, ngay_het_han moi phai som hon ngay_het_han goc."
                                )
                    else:
                        if expires_at is not None:
                            raise ValueError(f"Bien phap '{new_measure}' khong su dung ngay_het_han.")
                        if new_rank == orig_rank:
                            raise ValueError(
                                f"Bien phap giam nhe phai nhe hon che tai goc '{original_measure}'."
                            )

                    log_measure = new_measure

                else:
                    if new_measure is not None or expires_at is not None:
                        raise ValueError(
                            "Quyet dinh 'Giữ nguyên' khong su dung bien_phap_moi hoac ngay_het_han."
                        )

                cur.execute(
                    """
                    UPDATE khieu_nai
                    SET trang_thai = 'Đã xử lý',
                        ma_quan_tri_vien_xu_ly = %s,
                        quyet_dinh = %s,
                        ly_do_quyet_dinh = %s,
                        ngay_xu_ly = CURRENT_TIMESTAMP
                    WHERE ma_khieu_nai = %s
                    RETURNING
                        ma_khieu_nai,
                        ma_nhat_ky_bi_khieu_nai,
                        ma_phieu_ho_tro_chuyen_tu,
                        trang_thai,
                        ma_quan_tri_vien_xu_ly,
                        quyet_dinh,
                        ly_do_quyet_dinh,
                        ngay_gui,
                        ngay_xu_ly;
                    """,
                    (admin_id, decision, clean_reason, appeal_id),
                )
                updated_appeal = dict(cur.fetchone())

                moderation_log = None
                if log_measure is not None:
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
                            appeal["ma_bao_cao"],
                            appeal["ma_tai_khoan_bi_xu_ly"],
                            admin_id,
                            log_measure,
                            parsed_expiry,
                            clean_reason,
                            appeal["ma_nhat_ky_bi_khieu_nai"],
                        ),
                    )
                    moderation_log = dict(cur.fetchone())

                reply_content = (
                    f"[Ket qua giai quyet khieu nai #{appeal_id}] "
                    f"Quyet dinh: {decision}. Ly do: {clean_reason}"
                )
                if log_measure is not None:
                    reply_content += f" (Bien phap cap nhat: {log_measure})."

                cur.execute(
                    """
                    INSERT INTO trao_doi_phieu (
                        ma_phieu,
                        ma_quan_tri_vien,
                        noi_dung
                    )
                    VALUES (%s, %s, %s)
                    RETURNING
                        ma_trao_doi,
                        ma_phieu,
                        ma_quan_tri_vien,
                        noi_dung,
                        ngay_gui;
                    """,
                    (
                        appeal["ma_phieu_ho_tro_chuyen_tu"],
                        admin_id,
                        reply_content[:2000],
                    ),
                )
                ticket_reply = dict(cur.fetchone())

                cur.execute(
                    """
                    UPDATE phieu_ho_tro
                    SET trang_thai = 'Đã đóng',
                        ma_quan_tri_vien_phu_trach = COALESCE(ma_quan_tri_vien_phu_trach, %s),
                        ngay_dong = CURRENT_TIMESTAMP
                    WHERE ma_phieu = %s
                    RETURNING
                        ma_phieu,
                        ma_nguoi_dung,
                        trang_thai,
                        ma_quan_tri_vien_phu_trach,
                        ngay_dong;
                    """,
                    (admin_id, appeal["ma_phieu_ho_tro_chuyen_tu"]),
                )
                updated_ticket = dict(cur.fetchone())

            conn.commit()
            return {
                "appeal": updated_appeal,
                "moderation_log": moderation_log,
                "ticket_reply": ticket_reply,
                "ticket": updated_ticket,
                "target_user_id": appeal["ma_tai_khoan_bi_xu_ly"],
            }
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
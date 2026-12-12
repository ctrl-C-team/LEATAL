from datetime import datetime, timezone
from psycopg2.extras import RealDictCursor
from core.database import get_db_connection


class ModerationReportModel:
    """[MOD-06][KD-02-01][KD-03-01][KD-04-01] Xu ly CSDL: Hang doi bao cao vi pham, nhan xu ly va ra quyet dinh che tai."""

    VALID_STATUSES = (
        "Tiếp nhận",
        "Đang xem xét",
        "Đã xử lý",
        "Bác bỏ",
    )

    VALID_SEVERITIES = (
        "Nhẹ",
        "Nặng",
        "Khẩn cấp",
    )

    RESOLUTION_MEASURES = (
        "Bác báo cáo",
        "Nhắc nhở",
        "Cảnh cáo",
        "Hạn chế ghép",
        "Tạm khóa",
        "Đề xuất khóa vĩnh viễn",
        "Khóa vĩnh viễn",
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
    def get_report_queue(
        status: str | None = None,
        severity: str | None = None,
        assigned_admin_id: int | None = None,
        unassigned_only: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict]:
        """[MOD-06][KD-02-01] Lay hang doi bao cao vi pham, uu tien muc do Khan cap -> Nang -> Nhe va cu -> moi."""
        if status is not None and status not in ModerationReportModel.VALID_STATUSES:
            raise ValueError(f"Trang thai bao cao khong hop le: {status}")
        if severity is not None and severity not in ModerationReportModel.VALID_SEVERITIES:
            raise ValueError(f"Muc do uu tien khong hop le: {severity}")

        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                conditions = []
                params: list = []

                if status is not None:
                    conditions.append("bc.trang_thai = %s")
                    params.append(status)
                if severity is not None:
                    conditions.append("ld.muc_do = %s")
                    params.append(severity)
                if assigned_admin_id is not None:
                    conditions.append("bc.ma_quan_tri_vien_nhan = %s")
                    params.append(assigned_admin_id)
                elif unassigned_only:
                    conditions.append("bc.ma_quan_tri_vien_nhan IS NULL")

                where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
                params.extend([limit, offset])

                cur.execute(
                    f"""
                    SELECT
                        bc.ma_bao_cao,
                        bc.ma_nguoi_bao_cao,
                        u_rep.ten_hien_thi AS ten_nguoi_bao_cao,
                        bc.ma_nguoi_bi_bao_cao,
                        u_tgt.ten_hien_thi AS ten_nguoi_bi_bao_cao,
                        u_tgt.trang_thai_tai_khoan AS trang_thai_tai_khoan_bi_bao_cao,
                        bc.ma_ly_do,
                        ld.ten_ly_do,
                        ld.muc_do,
                        bc.ma_phien,
                        bc.ma_cuoc_tro_chuyen,
                        bc.mo_ta,
                        bc.trang_thai,
                        bc.ma_quan_tri_vien_nhan,
                        qtv.ten_hien_thi AS ten_quan_tri_vien_nhan,
                        bc.ngay_gui,
                        (
                            SELECT COUNT(*)
                            FROM bang_chung bg
                            WHERE bg.ma_bao_cao = bc.ma_bao_cao
                        ) AS so_bang_chung
                    FROM bao_cao_vi_pham bc
                    JOIN ly_do_bao_cao ld
                      ON ld.ma_ly_do = bc.ma_ly_do
                    JOIN nguoi_dung u_rep
                      ON u_rep.ma_nguoi_dung = bc.ma_nguoi_bao_cao
                    JOIN nguoi_dung u_tgt
                      ON u_tgt.ma_nguoi_dung = bc.ma_nguoi_bi_bao_cao
                    LEFT JOIN quan_tri_vien qtv
                      ON qtv.ma_quan_tri_vien = bc.ma_quan_tri_vien_nhan
                    {where_clause}
                    ORDER BY
                        CASE ld.muc_do
                            WHEN 'Khẩn cấp' THEN 1
                            WHEN 'Nặng' THEN 2
                            ELSE 3
                        END ASC,
                        bc.ngay_gui ASC
                    LIMIT %s OFFSET %s;
                    """,
                    tuple(params),
                )
                return [dict(row) for row in cur.fetchall()]
        finally:
            conn.close()

    @staticmethod
    def get_report_detail(report_id: int) -> dict | None:
        """[MOD-06][KD-03-01] Xem chi tiet 1 bao cao kem bang chung, ket qua xu ly va lich su che tai cua nguoi bi bao cao."""
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        bc.ma_bao_cao,
                        bc.ma_nguoi_bao_cao,
                        u_rep.ten_hien_thi AS ten_nguoi_bao_cao,
                        u_rep.email AS email_nguoi_bao_cao,
                        bc.ma_nguoi_bi_bao_cao,
                        u_tgt.ten_hien_thi AS ten_nguoi_bi_bao_cao,
                        u_tgt.email AS email_nguoi_bi_bao_cao,
                        u_tgt.trang_thai_tai_khoan AS trang_thai_tai_khoan_bi_bao_cao,
                        bc.ma_ly_do,
                        ld.ten_ly_do,
                        ld.muc_do,
                        bc.ma_phien,
                        bc.ma_cuoc_tro_chuyen,
                        bc.ma_phien_dang_nhap,
                        bc.mo_ta,
                        bc.trang_thai,
                        bc.ma_quan_tri_vien_nhan,
                        qtv.ten_hien_thi AS ten_quan_tri_vien_nhan,
                        bc.ngay_gui
                    FROM bao_cao_vi_pham bc
                    JOIN ly_do_bao_cao ld
                      ON ld.ma_ly_do = bc.ma_ly_do
                    JOIN nguoi_dung u_rep
                      ON u_rep.ma_nguoi_dung = bc.ma_nguoi_bao_cao
                    JOIN nguoi_dung u_tgt
                      ON u_tgt.ma_nguoi_dung = bc.ma_nguoi_bi_bao_cao
                    LEFT JOIN quan_tri_vien qtv
                      ON qtv.ma_quan_tri_vien = bc.ma_quan_tri_vien_nhan
                    WHERE bc.ma_bao_cao = %s;
                    """,
                    (report_id,),
                )
                report = cur.fetchone()
                if not report:
                    return None

                cur.execute(
                    """
                    SELECT
                        ma_bang_chung,
                        ma_bao_cao,
                        loai_bang_chung,
                        noi_dung,
                        duong_dan_tep,
                        ma_bam,
                        ngay_tao
                    FROM bang_chung
                    WHERE ma_bao_cao = %s
                    ORDER BY ma_bang_chung ASC;
                    """,
                    (report_id,),
                )
                evidences = [dict(row) for row in cur.fetchall()]

                cur.execute(
                    """
                    SELECT
                        nk.ma_nhat_ky,
                        nk.ma_bao_cao,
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
                    WHERE nk.ma_tai_khoan_bi_xu_ly = %s
                    ORDER BY nk.ngay_xu_ly DESC
                    LIMIT 20;
                    """,
                    (report["ma_nguoi_bi_bao_cao"],),
                )
                sanction_history = [dict(row) for row in cur.fetchall()]

                cur.execute(
                    """
                    SELECT
                        COUNT(*) AS tong_bao_cao_da_gui,
                        COUNT(*) FILTER (WHERE trang_thai = 'Đã xử lý') AS so_bao_cao_hop_le,
                        COUNT(*) FILTER (WHERE trang_thai = 'Bác bỏ') AS so_bao_cao_bac_bo,
                        COUNT(*) FILTER (WHERE trang_thai IN ('Tiếp nhận', 'Đang xem xét')) AS so_bao_cao_dang_cho
                    FROM bao_cao_vi_pham
                    WHERE ma_nguoi_bao_cao = %s;
                    """,
                    (report["ma_nguoi_bao_cao"],),
                )
                rep_stats = cur.fetchone() or {}
                tong_gui = int(rep_stats.get("tong_bao_cao_da_gui") or 0)
                hop_le = int(rep_stats.get("so_bao_cao_hop_le") or 0)
                bac_bo = int(rep_stats.get("so_bao_cao_bac_bo") or 0)
                dang_cho = int(rep_stats.get("so_bao_cao_dang_cho") or 0)
                da_ket_luan = hop_le + bac_bo

                if da_ket_luan == 0:
                    ty_le_chinh_xac = None
                    muc_do_tin_cay = "Chưa đủ dữ liệu"
                else:
                    ty_le_chinh_xac = round((hop_le * 100.0) / da_ket_luan, 2)
                    if ty_le_chinh_xac >= 80.0:
                        muc_do_tin_cay = "Cao"
                    elif ty_le_chinh_xac >= 50.0:
                        muc_do_tin_cay = "Trung bình"
                    else:
                        muc_do_tin_cay = "Thấp (Cần thận trọng)"

                reporter_reliability = {
                    "ma_nguoi_bao_cao": report["ma_nguoi_bao_cao"],
                    "tong_bao_cao_da_gui": tong_gui,
                    "so_bao_cao_hop_le": hop_le,
                    "so_bao_cao_bac_bo": bac_bo,
                    "so_bao_cao_dang_cho": dang_cho,
                    "so_bao_cao_da_ket_luan": da_ket_luan,
                    "ty_le_chinh_xac_pct": ty_le_chinh_xac,
                    "muc_do_tin_cay": muc_do_tin_cay,
                }

                return {
                    "report": dict(report),
                    "evidences": evidences,
                    "sanction_history": sanction_history,
                    "reporter_reliability": reporter_reliability,
                }
        finally:
            conn.close()

    @staticmethod
    def claim_report(report_id: int, admin_id: int) -> dict:
        """[MOD-06][KD-02-01] Kiem duyet vien nhan xu ly bao cao ('Tiếp nhận' -> 'Đang xem xét')."""
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT ma_bao_cao, trang_thai, ma_quan_tri_vien_nhan
                    FROM bao_cao_vi_pham
                    WHERE ma_bao_cao = %s
                    FOR UPDATE;
                    """,
                    (report_id,),
                )
                report = cur.fetchone()
                if not report:
                    raise LookupError("Khong tim thay bao cao vi pham.")

                if report["trang_thai"] in ("Đã xử lý", "Bác bỏ"):
                    raise ValueError("Bao cao nay da duoc dong, khong the nhan xu ly.")

                if (
                    report["trang_thai"] == "Đang xem xét"
                    and report["ma_quan_tri_vien_nhan"] is not None
                    and report["ma_quan_tri_vien_nhan"] != admin_id
                ):
                    raise PermissionError("Bao cao nay da duoc kiem duyet vien khac nhan xu ly.")

                cur.execute(
                    """
                    UPDATE bao_cao_vi_pham
                    SET trang_thai = 'Đang xem xét',
                        ma_quan_tri_vien_nhan = %s
                    WHERE ma_bao_cao = %s
                    RETURNING
                        ma_bao_cao,
                        ma_nguoi_bao_cao,
                        ma_nguoi_bi_bao_cao,
                        trang_thai,
                        ma_quan_tri_vien_nhan,
                        ngay_gui;
                    """,
                    (admin_id, report_id),
                )
                updated = dict(cur.fetchone())

            conn.commit()
            return updated
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def resolve_report(
        report_id: int,
        admin_id: int,
        is_super_admin: bool,
        measure: str,
        reason: str,
        expires_at: str | datetime | None = None,
    ) -> dict:
        """
        [MOD-06][KD-04-01] Ra quyet dinh xu ly bao cao vi pham:
        - Ghi ban ghi vao nhat_ky_kiem_duyet.
        - Cap nhat trang_thai bao_cao_vi_pham ('Bác bỏ' neu Bac bao cao, nguoc lai 'Đã xử lý').
        - Chi Super Admin moi duoc ap dung truc tiep 'Khóa vĩnh viễn'.
        - Thu hoi toan bo phien_dang_nhap dang hoat dong khi 'Tạm khóa' hoac 'Khóa vĩnh viễn'.
        """
        if measure not in ModerationReportModel.RESOLUTION_MEASURES:
            raise ValueError(f"Bien phap xu ly khong hop le: {measure}")

        if measure == "Khóa vĩnh viễn" and not is_super_admin:
            raise PermissionError(
                "Chi Super Admin moi co quyen ap dung truc tiep 'Khóa vĩnh viễn'. "
                "Kiem duyet vien vui long chon 'Đề xuất khóa vĩnh viễn'."
            )

        clean_reason = (reason or "").strip()
        if not clean_reason or len(clean_reason) > 500:
            raise ValueError("Ly do quyet dinh khong hop le (bat buoc, toi da 500 ky tu).")

        parsed_expiry = None
        if measure in ModerationReportModel.MEASURES_REQUIRING_EXPIRY:
            parsed_expiry = ModerationReportModel._parse_future_expiry(expires_at)
        elif expires_at is not None:
            raise ValueError(f"Bien phap '{measure}' khong su dung ngay_het_han.")

        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        ma_bao_cao,
                        ma_nguoi_bao_cao,
                        ma_nguoi_bi_bao_cao,
                        trang_thai,
                        ma_quan_tri_vien_nhan
                    FROM bao_cao_vi_pham
                    WHERE ma_bao_cao = %s
                    FOR UPDATE;
                    """,
                    (report_id,),
                )
                report = cur.fetchone()
                if not report:
                    raise LookupError("Khong tim thay bao cao vi pham.")

                if report["trang_thai"] in ("Đã xử lý", "Bác bỏ"):
                    raise ValueError("Bao cao nay da duoc xu ly truoc do.")

                if (
                    report["ma_quan_tri_vien_nhan"] is not None
                    and report["ma_quan_tri_vien_nhan"] != admin_id
                    and not is_super_admin
                ):
                    raise PermissionError(
                        "Bao cao nay dang do kiem duyet vien khac phu trach."
                    )

                new_status = "Bác bỏ" if measure == "Bác báo cáo" else "Đã xử lý"

                cur.execute(
                    """
                    UPDATE bao_cao_vi_pham
                    SET trang_thai = %s,
                        ma_quan_tri_vien_nhan = COALESCE(ma_quan_tri_vien_nhan, %s)
                    WHERE ma_bao_cao = %s
                    RETURNING
                        ma_bao_cao,
                        ma_nguoi_bao_cao,
                        ma_nguoi_bi_bao_cao,
                        trang_thai,
                        ma_quan_tri_vien_nhan,
                        ngay_gui;
                    """,
                    (new_status, admin_id, report_id),
                )
                updated_report = dict(cur.fetchone())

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
                    VALUES (%s, %s, %s, %s, %s, %s)
                    RETURNING
                        ma_nhat_ky,
                        ma_bao_cao,
                        ma_tai_khoan_bi_xu_ly,
                        ma_nguoi_xu_ly,
                        bien_phap,
                        ngay_het_han,
                        ly_do,
                        ngay_xu_ly;
                    """,
                    (
                        report_id,
                        report["ma_nguoi_bi_bao_cao"],
                        admin_id,
                        measure,
                        parsed_expiry,
                        clean_reason,
                    ),
                )
                moderation_log = dict(cur.fetchone())

                revoked_sessions = 0
                if measure in ModerationReportModel.MEASURES_REVOKING_SESSIONS:
                    cur.execute(
                        """
                        UPDATE phien_dang_nhap
                        SET thoi_diem_thu_hoi = CURRENT_TIMESTAMP
                        WHERE ma_nguoi_dung = %s
                          AND thoi_diem_thu_hoi IS NULL;
                        """,
                        (report["ma_nguoi_bi_bao_cao"],),
                    )
                    revoked_sessions = cur.rowcount

            conn.commit()
            return {
                "report": updated_report,
                "moderation_log": moderation_log,
                "revoked_sessions": revoked_sessions,
            }
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
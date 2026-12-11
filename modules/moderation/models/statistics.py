from datetime import date, datetime
from psycopg2.extras import RealDictCursor
from core.database import get_db_connection


class ModerationStatisticsModel:
    """[MOD-06][KD-07-01] Thong ke bao cao vi pham, ty le xu ly tu dong, tai pham va khieu nai."""

    SANCTION_ACTIONS = (
        "Nhắc nhở",
        "Cảnh cáo",
        "Tạm khóa",
        "Khóa vĩnh viễn",
    )

    REPORT_RESOLUTION_ACTIONS = (
        "Nhắc nhở",
        "Cảnh cáo",
        "Tạm khóa",
        "Đề xuất khóa vĩnh viễn",
        "Khóa vĩnh viễn",
        "Bác báo cáo",
    )

    @staticmethod
    def _parse_date(raw_value: str | date | None, field_name: str) -> date | None:
        if raw_value is None:
            return None
        if isinstance(raw_value, date) and not isinstance(raw_value, datetime):
            return raw_value
        if isinstance(raw_value, str):
            cleaned = raw_value.strip()
            if not cleaned:
                return None
            try:
                return datetime.strptime(cleaned, "%Y-%m-%d").date()
            except ValueError:
                raise ValueError(f"{field_name} phai dung dinh dang YYYY-MM-DD.")
        raise ValueError(f"{field_name} khong hop le.")

    @staticmethod
    def _to_float(value, digits: int = 2) -> float | None:
        if value is None:
            return None
        return round(float(value), digits)

    @staticmethod
    def _build_where(
        date_col: str,
        start_date: date | None,
        end_date: date | None,
        admin_col: str | None = None,
        moderator_id: int | None = None,
        extra_conditions: list[str] | None = None,
    ) -> tuple[str, tuple]:
        conditions = list(extra_conditions or [])
        params: list = []

        if start_date is not None:
            conditions.append(f"{date_col} >= %s")
            params.append(start_date)
        if end_date is not None:
            conditions.append(f"{date_col} < (%s::date + INTERVAL '1 day')")
            params.append(end_date)
        if admin_col is not None and moderator_id is not None:
            conditions.append(f"{admin_col} = %s")
            params.append(moderator_id)

        where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        return where_clause, tuple(params)

    @staticmethod
    def get_overview_statistics(
        date_from: str | date | None = None,
        date_to: str | date | None = None,
        moderator_id: int | None = None,
    ) -> dict:
        """[MOD-06][KD-07-01] Tong hop thong ke bao cao, ty le xu ly tu dong, tai pham va khieu nai."""
        start_date = ModerationStatisticsModel._parse_date(date_from, "date_from")
        end_date = ModerationStatisticsModel._parse_date(date_to, "date_to")
        if start_date and end_date and start_date > end_date:
            raise ValueError("date_from khong duoc lon hon date_to.")

        bc_where, bc_params = ModerationStatisticsModel._build_where(
            date_col="bc.ngay_gui",
            start_date=start_date,
            end_date=end_date,
            admin_col="bc.ma_quan_tri_vien_nhan",
            moderator_id=moderator_id,
        )
        nk_where, nk_params = ModerationStatisticsModel._build_where(
            date_col="nk.ngay_xu_ly",
            start_date=start_date,
            end_date=end_date,
            admin_col="nk.ma_nguoi_xu_ly",
            moderator_id=moderator_id,
        )
        kn_where, kn_params = ModerationStatisticsModel._build_where(
            date_col="kn.ngay_gui",
            start_date=start_date,
            end_date=end_date,
            admin_col="kn.ma_quan_tri_vien_xu_ly",
            moderator_id=moderator_id,
        )

        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                # 1. Tong quan bao cao vi pham & thoi gian xu ly trung binh
                cur.execute(
                    f"""
                    WITH filtered_reports AS (
                        SELECT
                            bc.ma_bao_cao,
                            bc.ma_ly_do,
                            bc.trang_thai,
                            bc.ma_quan_tri_vien_nhan,
                            bc.ngay_gui
                        FROM bao_cao_vi_pham bc
                        {bc_where}
                    ),
                    first_resolutions AS (
                        SELECT
                            nk.ma_bao_cao,
                            MIN(nk.ngay_xu_ly) AS ngay_xu_ly_dau_tien
                        FROM nhat_ky_kiem_duyet nk
                        JOIN filtered_reports fr
                          ON fr.ma_bao_cao = nk.ma_bao_cao
                        WHERE nk.bien_phap = ANY(%s)
                        GROUP BY nk.ma_bao_cao
                    )
                    SELECT
                        COUNT(*) AS tong_bao_cao,
                        COUNT(*) FILTER (WHERE fr.trang_thai = 'Tiếp nhận') AS so_tiep_nhan,
                        COUNT(*) FILTER (WHERE fr.trang_thai = 'Đang xem xét') AS so_dang_xem_xet,
                        COUNT(*) FILTER (WHERE fr.trang_thai = 'Đã xử lý') AS so_da_xu_ly,
                        COUNT(*) FILTER (WHERE fr.trang_thai = 'Bác bỏ') AS so_bac_bo,
                        COUNT(*) FILTER (WHERE fr.ma_quan_tri_vien_nhan IS NULL) AS so_chua_nhan_xu_ly,
                        COUNT(*) FILTER (
                            WHERE fr.trang_thai IN ('Tiếp nhận', 'Đang xem xét')
                              AND fr.ngay_gui < (CURRENT_TIMESTAMP - INTERVAL '24 hours')
                        ) AS so_qua_han_24h,
                        AVG(
                            EXTRACT(EPOCH FROM (res.ngay_xu_ly_dau_tien - fr.ngay_gui)) / 3600.0
                        ) FILTER (
                            WHERE res.ngay_xu_ly_dau_tien IS NOT NULL
                              AND res.ngay_xu_ly_dau_tien >= fr.ngay_gui
                        ) AS thoi_gian_xu_ly_tb_gio
                    FROM filtered_reports fr
                    LEFT JOIN first_resolutions res
                      ON res.ma_bao_cao = fr.ma_bao_cao;
                    """,
                    bc_params + (list(ModerationStatisticsModel.REPORT_RESOLUTION_ACTIONS),),
                )
                raw_reports = dict(cur.fetchone())
                total_reports = int(raw_reports["tong_bao_cao"] or 0)
                resolved_reports = int(raw_reports["so_da_xu_ly"] or 0)
                dismissed_reports = int(raw_reports["so_bac_bo"] or 0)

                reports_summary = {
                    "tong_bao_cao": total_reports,
                    "so_tiep_nhan": int(raw_reports["so_tiep_nhan"] or 0),
                    "so_dang_xem_xet": int(raw_reports["so_dang_xem_xet"] or 0),
                    "so_da_xu_ly": resolved_reports,
                    "so_bac_bo": dismissed_reports,
                    "so_chua_nhan_xu_ly": int(raw_reports["so_chua_nhan_xu_ly"] or 0),
                    "so_qua_han_24h": int(raw_reports["so_qua_han_24h"] or 0),
                    "ty_le_da_xu_ly_pct": (
                        round((resolved_reports / total_reports) * 100.0, 2)
                        if total_reports > 0
                        else 0.0
                    ),
                    "ty_le_bac_bo_pct": (
                        round((dismissed_reports / total_reports) * 100.0, 2)
                        if total_reports > 0
                        else 0.0
                    ),
                    "thoi_gian_xu_ly_tb_gio": ModerationStatisticsModel._to_float(
                        raw_reports["thoi_gian_xu_ly_tb_gio"]
                    ),
                }

                # 2. Bao cao theo ly do & muc do nghiem trong
                cur.execute(
                    f"""
                    SELECT
                        ld.ma_ly_do,
                        ld.ten_ly_do,
                        ld.muc_do,
                        COUNT(*) AS tong_bao_cao,
                        COUNT(*) FILTER (WHERE bc.trang_thai = 'Đã xử lý') AS so_da_xu_ly,
                        COUNT(*) FILTER (WHERE bc.trang_thai = 'Bác bỏ') AS so_bac_bo
                    FROM bao_cao_vi_pham bc
                    JOIN ly_do_bao_cao ld
                      ON ld.ma_ly_do = bc.ma_ly_do
                    {bc_where}
                    GROUP BY ld.ma_ly_do, ld.ten_ly_do, ld.muc_do
                    ORDER BY tong_bao_cao DESC, ld.ma_ly_do ASC;
                    """,
                    bc_params,
                )
                reports_by_reason = []
                for row in cur.fetchall():
                    item = dict(row)
                    item["tong_bao_cao"] = int(item["tong_bao_cao"] or 0)
                    item["so_da_xu_ly"] = int(item["so_da_xu_ly"] or 0)
                    item["so_bac_bo"] = int(item["so_bac_bo"] or 0)
                    reports_by_reason.append(item)

                cur.execute(
                    f"""
                    SELECT
                        ld.muc_do,
                        COUNT(*) AS tong_bao_cao,
                        COUNT(*) FILTER (WHERE bc.trang_thai = 'Đã xử lý') AS so_da_xu_ly,
                        COUNT(*) FILTER (WHERE bc.trang_thai = 'Bác bỏ') AS so_bac_bo
                    FROM bao_cao_vi_pham bc
                    JOIN ly_do_bao_cao ld
                      ON ld.ma_ly_do = bc.ma_ly_do
                    {bc_where}
                    GROUP BY ld.muc_do
                    ORDER BY
                        CASE ld.muc_do
                            WHEN 'Khẩn cấp' THEN 1
                            WHEN 'Nặng' THEN 2
                            ELSE 3
                        END ASC;
                    """,
                    bc_params,
                )
                reports_by_severity = []
                for row in cur.fetchall():
                    item = dict(row)
                    item["tong_bao_cao"] = int(item["tong_bao_cao"] or 0)
                    item["so_da_xu_ly"] = int(item["so_da_xu_ly"] or 0)
                    item["so_bac_bo"] = int(item["so_bac_bo"] or 0)
                    reports_by_severity.append(item)

                # 3. Xu huong bao cao theo ngay
                cur.execute(
                    f"""
                    SELECT
                        DATE(bc.ngay_gui) AS ngay,
                        COUNT(*) AS so_bao_cao,
                        COUNT(*) FILTER (WHERE bc.trang_thai = 'Đã xử lý') AS so_da_xu_ly,
                        COUNT(*) FILTER (WHERE bc.trang_thai = 'Bác bỏ') AS so_bac_bo
                    FROM bao_cao_vi_pham bc
                    {bc_where}
                    GROUP BY DATE(bc.ngay_gui)
                    ORDER BY ngay ASC;
                    """,
                    bc_params,
                )
                daily_report_trend = []
                for row in cur.fetchall():
                    item = dict(row)
                    if item["ngay"] is not None:
                        item["ngay"] = item["ngay"].isoformat()
                    item["so_bao_cao"] = int(item["so_bao_cao"] or 0)
                    item["so_da_xu_ly"] = int(item["so_da_xu_ly"] or 0)
                    item["so_bac_bo"] = int(item["so_bac_bo"] or 0)
                    daily_report_trend.append(item)

                # 4. Ty le xu ly tu dong (ma_nguoi_xu_ly IS NULL) vs thu cong & phan bo bien phap
                cur.execute(
                    f"""
                    SELECT
                        COUNT(*) AS tong_thao_tac,
                        COUNT(*) FILTER (WHERE nk.ma_nguoi_xu_ly IS NULL) AS so_xu_ly_tu_dong,
                        COUNT(*) FILTER (WHERE nk.ma_nguoi_xu_ly IS NOT NULL) AS so_xu_ly_thu_cong,
                        COUNT(*) FILTER (
                            WHERE nk.ma_nguoi_xu_ly IS NULL AND nk.bien_phap = 'Hạn chế ghép'
                        ) AS so_tu_dong_han_che_ghep,
                        COUNT(*) FILTER (
                            WHERE nk.ma_nguoi_xu_ly IS NULL AND nk.bien_phap IN ('Mở khóa', 'Gỡ hạn chế')
                        ) AS so_tu_dong_mo_khoa_het_han
                    FROM nhat_ky_kiem_duyet nk
                    {nk_where};
                    """,
                    nk_params,
                )
                raw_auto = dict(cur.fetchone())
                total_actions = int(raw_auto["tong_thao_tac"] or 0)
                auto_actions = int(raw_auto["so_xu_ly_tu_dong"] or 0)
                manual_actions = int(raw_auto["so_xu_ly_thu_cong"] or 0)

                automation_summary = {
                    "tong_thao_tac_kiem_duyet": total_actions,
                    "so_xu_ly_tu_dong": auto_actions,
                    "so_xu_ly_thu_cong": manual_actions,
                    "ty_le_xu_ly_tu_dong_pct": (
                        round((auto_actions / total_actions) * 100.0, 2)
                        if total_actions > 0
                        else 0.0
                    ),
                    "ty_le_xu_ly_thu_cong_pct": (
                        round((manual_actions / total_actions) * 100.0, 2)
                        if total_actions > 0
                        else 0.0
                    ),
                    "so_tu_dong_han_che_ghep": int(raw_auto["so_tu_dong_han_che_ghep"] or 0),
                    "so_tu_dong_mo_khoa_het_han": int(raw_auto["so_tu_dong_mo_khoa_het_han"] or 0),
                }

                cur.execute(
                    f"""
                    SELECT
                        nk.bien_phap,
                        COUNT(*) AS tong_so,
                        COUNT(*) FILTER (WHERE nk.ma_nguoi_xu_ly IS NULL) AS so_tu_dong,
                        COUNT(*) FILTER (WHERE nk.ma_nguoi_xu_ly IS NOT NULL) AS so_thu_cong
                    FROM nhat_ky_kiem_duyet nk
                    {nk_where}
                    GROUP BY nk.bien_phap
                    ORDER BY tong_so DESC, nk.bien_phap ASC;
                    """,
                    nk_params,
                )
                actions_breakdown = []
                for row in cur.fetchall():
                    item = dict(row)
                    item["tong_so"] = int(item["tong_so"] or 0)
                    item["so_tu_dong"] = int(item["so_tu_dong"] or 0)
                    item["so_thu_cong"] = int(item["so_thu_cong"] or 0)
                    actions_breakdown.append(item)

                # 5. Hieu suat theo kiem duyet vien (va He thong tu dong)
                cur.execute(
                    f"""
                    SELECT
                        nk.ma_nguoi_xu_ly,
                        COALESCE(qtv.ten_hien_thi, 'Hệ thống tự động') AS ten_nguoi_xu_ly,
                        qtv.email AS email_nguoi_xu_ly,
                        COUNT(*) AS tong_thao_tac,
                        COUNT(*) FILTER (WHERE nk.bien_phap = ANY(%s)) AS so_ap_dung_che_tai,
                        COUNT(*) FILTER (WHERE nk.bien_phap = 'Bác báo cáo') AS so_bac_bao_cao
                    FROM nhat_ky_kiem_duyet nk
                    LEFT JOIN quan_tri_vien qtv
                      ON qtv.ma_quan_tri_vien = nk.ma_nguoi_xu_ly
                    {nk_where}
                    GROUP BY nk.ma_nguoi_xu_ly, qtv.ten_hien_thi, qtv.email
                    ORDER BY tong_thao_tac DESC, nk.ma_nguoi_xu_ly ASC NULLS FIRST;
                    """,
                    (list(ModerationStatisticsModel.SANCTION_ACTIONS),) + nk_params,
                )
                by_moderator = []
                for row in cur.fetchall():
                    item = dict(row)
                    item["tong_thao_tac"] = int(item["tong_thao_tac"] or 0)
                    item["so_ap_dung_che_tai"] = int(item["so_ap_dung_che_tai"] or 0)
                    item["so_bac_bao_cao"] = int(item["so_bac_bao_cao"] or 0)
                    by_moderator.append(item)

                # 6. Thong ke tai pham (tai khoan co tu 2 lan bi che tai tro len)
                period_extra = ["nk.bien_phap = ANY(%s)"]
                period_where, period_tail_params = ModerationStatisticsModel._build_where(
                    date_col="nk.ngay_xu_ly",
                    start_date=start_date,
                    end_date=end_date,
                    admin_col="nk.ma_nguoi_xu_ly",
                    moderator_id=moderator_id,
                    extra_conditions=period_extra,
                )
                period_params = (list(ModerationStatisticsModel.SANCTION_ACTIONS),) + period_tail_params

                upto_conditions = ["nk.bien_phap = ANY(%s)"]
                upto_params: list = [list(ModerationStatisticsModel.SANCTION_ACTIONS)]
                if end_date is not None:
                    upto_conditions.append("nk.ngay_xu_ly < (%s::date + INTERVAL '1 day')")
                    upto_params.append(end_date)
                upto_where = f"WHERE {' AND '.join(upto_conditions)}"

                cur.execute(
                    f"""
                    WITH period_sanctioned_users AS (
                        SELECT DISTINCT nk.ma_tai_khoan_bi_xu_ly
                        FROM nhat_ky_kiem_duyet nk
                        {period_where}
                    ),
                    user_violation_counts AS (
                        SELECT
                            nk.ma_tai_khoan_bi_xu_ly,
                            COUNT(*) AS tong_lan_che_tai
                        FROM nhat_ky_kiem_duyet nk
                        JOIN period_sanctioned_users psu
                          ON psu.ma_tai_khoan_bi_xu_ly = nk.ma_tai_khoan_bi_xu_ly
                        {upto_where}
                        GROUP BY nk.ma_tai_khoan_bi_xu_ly
                    )
                    SELECT
                        COUNT(*) AS tong_tai_khoan_bi_che_tai,
                        COUNT(*) FILTER (WHERE tong_lan_che_tai >= 2) AS so_tai_khoan_tai_pham,
                        AVG(tong_lan_che_tai) AS so_lan_che_tai_tb_moi_tai_khoan
                    FROM user_violation_counts;
                    """,
                    period_params + tuple(upto_params),
                )
                raw_recidivism = dict(cur.fetchone())
                sanctioned_users = int(raw_recidivism["tong_tai_khoan_bi_che_tai"] or 0)
                repeat_users = int(raw_recidivism["so_tai_khoan_tai_pham"] or 0)

                recidivism_summary = {
                    "tong_tai_khoan_bi_che_tai": sanctioned_users,
                    "so_tai_khoan_tai_pham": repeat_users,
                    "ty_le_tai_pham_pct": (
                        round((repeat_users / sanctioned_users) * 100.0, 2)
                        if sanctioned_users > 0
                        else 0.0
                    ),
                    "so_lan_che_tai_tb_moi_tai_khoan": ModerationStatisticsModel._to_float(
                        raw_recidivism["so_lan_che_tai_tb_moi_tai_khoan"]
                    ),
                }

                # 7. Thong ke khieu nai che tai
                cur.execute(
                    f"""
                    SELECT
                        COUNT(*) AS tong_khieu_nai,
                        COUNT(*) FILTER (WHERE kn.trang_thai = 'Chờ xử lý') AS so_cho_xu_ly,
                        COUNT(*) FILTER (WHERE kn.trang_thai = 'Đã xử lý') AS so_da_xu_ly,
                        COUNT(*) FILTER (WHERE kn.quyet_dinh = 'Giữ nguyên') AS so_giu_nguyen,
                        COUNT(*) FILTER (WHERE kn.quyet_dinh = 'Giảm nhẹ') AS so_giam_nhe,
                        COUNT(*) FILTER (WHERE kn.quyet_dinh = 'Gỡ phạt') AS so_go_phat,
                        AVG(
                            EXTRACT(EPOCH FROM (kn.ngay_xu_ly - kn.ngay_gui)) / 3600.0
                        ) FILTER (
                            WHERE kn.trang_thai = 'Đã xử lý'
                              AND kn.ngay_xu_ly IS NOT NULL
                              AND kn.ngay_xu_ly >= kn.ngay_gui
                        ) AS thoi_gian_xu_ly_tb_gio
                    FROM khieu_nai kn
                    {kn_where};
                    """,
                    kn_params,
                )
                raw_appeals = dict(cur.fetchone())
                total_appeals = int(raw_appeals["tong_khieu_nai"] or 0)
                processed_appeals = int(raw_appeals["so_da_xu_ly"] or 0)
                upheld_appeals = int(raw_appeals["so_giu_nguyen"] or 0)
                reduced_appeals = int(raw_appeals["so_giam_nhe"] or 0)
                overturned_appeals = int(raw_appeals["so_go_phat"] or 0)
                accepted_appeals = reduced_appeals + overturned_appeals

                appeals_summary = {
                    "tong_khieu_nai": total_appeals,
                    "so_cho_xu_ly": int(raw_appeals["so_cho_xu_ly"] or 0),
                    "so_da_xu_ly": processed_appeals,
                    "so_giu_nguyen": upheld_appeals,
                    "so_giam_nhe": reduced_appeals,
                    "so_go_phat": overturned_appeals,
                    "ty_le_giu_nguyen_pct": (
                        round((upheld_appeals / processed_appeals) * 100.0, 2)
                        if processed_appeals > 0
                        else 0.0
                    ),
                    "ty_le_thay_doi_che_tai_pct": (
                        round((accepted_appeals / processed_appeals) * 100.0, 2)
                        if processed_appeals > 0
                        else 0.0
                    ),
                    "thoi_gian_xu_ly_tb_gio": ModerationStatisticsModel._to_float(
                        raw_appeals["thoi_gian_xu_ly_tb_gio"]
                    ),
                }

                return {
                    "filters": {
                        "date_from": start_date.isoformat() if start_date else None,
                        "date_to": end_date.isoformat() if end_date else None,
                        "moderator_id": moderator_id,
                    },
                    "reports": reports_summary,
                    "reports_by_reason": reports_by_reason,
                    "reports_by_severity": reports_by_severity,
                    "daily_report_trend": daily_report_trend,
                    "automation": automation_summary,
                    "actions_breakdown": actions_breakdown,
                    "by_moderator": by_moderator,
                    "recidivism": recidivism_summary,
                    "appeals": appeals_summary,
                }
        finally:
            conn.close()

    @staticmethod
    def get_repeat_offenders(
        date_from: str | date | None = None,
        date_to: str | date | None = None,
        min_violations: int = 2,
        limit: int = 50,
        offset: int = 0,
    ) -> dict:
        """[MOD-06][KD-07-01] Tra cuu danh sach tai khoan tai pham (co tu min_violations lan bi che tai tro len)."""
        if min_violations < 2:
            raise ValueError("min_violations phai lon hon hoac bang 2.")

        start_date = ModerationStatisticsModel._parse_date(date_from, "date_from")
        end_date = ModerationStatisticsModel._parse_date(date_to, "date_to")
        if start_date and end_date and start_date > end_date:
            raise ValueError("date_from khong duoc lon hon date_to.")

        conditions = ["nk.bien_phap = ANY(%s)"]
        params: list = [list(ModerationStatisticsModel.SANCTION_ACTIONS)]

        if start_date is not None:
            conditions.append("nk.ngay_xu_ly >= %s")
            params.append(start_date)
        if end_date is not None:
            conditions.append("nk.ngay_xu_ly < (%s::date + INTERVAL '1 day')")
            params.append(end_date)

        where_clause = f"WHERE {' AND '.join(conditions)}"

        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    f"""
                    SELECT COUNT(*) AS total_count
                    FROM (
                        SELECT nk.ma_tai_khoan_bi_xu_ly
                        FROM nhat_ky_kiem_duyet nk
                        {where_clause}
                        GROUP BY nk.ma_tai_khoan_bi_xu_ly
                        HAVING COUNT(*) >= %s
                    ) t;
                    """,
                    tuple(params + [min_violations]),
                )
                total_count = int(cur.fetchone()["total_count"] or 0)

                cur.execute(
                    f"""
                    SELECT
                        u.ma_nguoi_dung,
                        u.ten_hien_thi,
                        u.email,
                        u.trang_thai_tai_khoan,
                        COUNT(*) AS tong_lan_che_tai,
                        COUNT(*) FILTER (WHERE nk.bien_phap = 'Nhắc nhở') AS so_nhac_nho,
                        COUNT(*) FILTER (WHERE nk.bien_phap = 'Cảnh cáo') AS so_canh_cao,
                        COUNT(*) FILTER (WHERE nk.bien_phap = 'Tạm khóa') AS so_tam_khoa,
                        COUNT(*) FILTER (WHERE nk.bien_phap = 'Khóa vĩnh viễn') AS so_khoa_vinh_vien,
                        MIN(nk.ngay_xu_ly) AS lan_che_tai_dau,
                        MAX(nk.ngay_xu_ly) AS lan_che_tai_cuoi
                    FROM nhat_ky_kiem_duyet nk
                    JOIN nguoi_dung u
                      ON u.ma_nguoi_dung = nk.ma_tai_khoan_bi_xu_ly
                    {where_clause}
                    GROUP BY u.ma_nguoi_dung, u.ten_hien_thi, u.email, u.trang_thai_tai_khoan
                    HAVING COUNT(*) >= %s
                    ORDER BY tong_lan_che_tai DESC, lan_che_tai_cuoi DESC
                    LIMIT %s OFFSET %s;
                    """,
                    tuple(params + [min_violations, limit, offset]),
                )
                items = []
                for row in cur.fetchall():
                    item = dict(row)
                    item["tong_lan_che_tai"] = int(item["tong_lan_che_tai"] or 0)
                    item["so_nhac_nho"] = int(item["so_nhac_nho"] or 0)
                    item["so_canh_cao"] = int(item["so_canh_cao"] or 0)
                    item["so_tam_khoa"] = int(item["so_tam_khoa"] or 0)
                    item["so_khoa_vinh_vien"] = int(item["so_khoa_vinh_vien"] or 0)
                    items.append(item)

                return {
                    "items": items,
                    "total_count": total_count,
                    "min_violations": min_violations,
                    "limit": limit,
                    "offset": offset,
                }
        finally:
            conn.close()
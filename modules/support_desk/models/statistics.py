from datetime import date, datetime
from psycopg2.extras import RealDictCursor
from core.database import get_db_connection


class SupportStatisticsModel:
    """[MOD-08][HT-03-01] Tra cuu lich su va thong ke xu ly phieu ho tro."""

    VALID_STATUSES = (
        "Mới",
        "Đang xử lý",
        "Chờ người dùng",
        "Chuyển kiểm duyệt",
        "Đã đóng",
    )

    VALID_CATEGORIES = (
        "Hỗ trợ kỹ thuật",
        "Thắc mắc tài khoản",
        "Khiếu nại chế tài",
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
    def get_overview_statistics(
        date_from: str | date | None = None,
        date_to: str | date | None = None,
        assigned_admin_id: int | None = None,
    ) -> dict:
        """[MOD-08][HT-03-01] Tong hop chi so xu ly ho tro: tong quan, theo phan loai, theo nhan vien va xu huong theo ngay."""
        start_date = SupportStatisticsModel._parse_date(date_from, "date_from")
        end_date = SupportStatisticsModel._parse_date(date_to, "date_to")
        if start_date and end_date and start_date > end_date:
            raise ValueError("date_from khong duoc lon hon date_to.")

        conditions = []
        params: list = []

        if start_date is not None:
            conditions.append("pt.ngay_tao >= %s")
            params.append(start_date)
        if end_date is not None:
            conditions.append("pt.ngay_tao < (%s::date + INTERVAL '1 day')")
            params.append(end_date)
        if assigned_admin_id is not None:
            conditions.append("pt.ma_quan_tri_vien_phu_trach = %s")
            params.append(assigned_admin_id)

        where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        query_params = tuple(params)

        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                # 1. Tong quan & thoi gian phan hoi / xu ly trung binh
                cur.execute(
                    f"""
                    WITH filtered_tickets AS (
                        SELECT
                            pt.ma_phieu,
                            pt.phan_loai,
                            pt.trang_thai,
                            pt.ma_quan_tri_vien_phu_trach,
                            pt.ngay_tao,
                            pt.ngay_dong
                        FROM phieu_ho_tro pt
                        {where_clause}
                    ),
                    first_admin_replies AS (
                        SELECT
                            td.ma_phieu,
                            MIN(td.ngay_gui) AS ngay_phan_hoi_dau_tien
                        FROM trao_doi_phieu td
                        JOIN filtered_tickets ft
                          ON ft.ma_phieu = td.ma_phieu
                        WHERE td.ma_quan_tri_vien IS NOT NULL
                        GROUP BY td.ma_phieu
                    )
                    SELECT
                        COUNT(*) AS tong_phieu,
                        COUNT(*) FILTER (WHERE ft.trang_thai = 'Mới') AS so_phieu_moi,
                        COUNT(*) FILTER (WHERE ft.trang_thai = 'Đang xử lý') AS so_phieu_dang_xu_ly,
                        COUNT(*) FILTER (WHERE ft.trang_thai = 'Chờ người dùng') AS so_phieu_cho_nguoi_dung,
                        COUNT(*) FILTER (WHERE ft.trang_thai = 'Chuyển kiểm duyệt') AS so_phieu_chuyen_kiem_duyet,
                        COUNT(*) FILTER (WHERE ft.trang_thai = 'Đã đóng') AS so_phieu_da_dong,
                        COUNT(*) FILTER (WHERE ft.ma_quan_tri_vien_phu_trach IS NULL) AS so_phieu_chua_phan_cong,
                        AVG(
                            EXTRACT(EPOCH FROM (ft.ngay_dong - ft.ngay_tao)) / 3600.0
                        ) FILTER (
                            WHERE ft.trang_thai = 'Đã đóng' AND ft.ngay_dong IS NOT NULL
                        ) AS thoi_gian_xu_ly_tb_gio,
                        AVG(
                            EXTRACT(EPOCH FROM (far.ngay_phan_hoi_dau_tien - ft.ngay_tao)) / 3600.0
                        ) FILTER (
                            WHERE far.ngay_phan_hoi_dau_tien IS NOT NULL
                              AND far.ngay_phan_hoi_dau_tien >= ft.ngay_tao
                        ) AS thoi_gian_phan_hoi_dau_tb_gio
                    FROM filtered_tickets ft
                    LEFT JOIN first_admin_replies far
                      ON far.ma_phieu = ft.ma_phieu;
                    """,
                    query_params,
                )
                raw_summary = dict(cur.fetchone())
                total = int(raw_summary["tong_phieu"] or 0)
                closed = int(raw_summary["so_phieu_da_dong"] or 0)
                escalated = int(raw_summary["so_phieu_chuyen_kiem_duyet"] or 0)

                summary = {
                    "tong_phieu": total,
                    "so_phieu_moi": int(raw_summary["so_phieu_moi"] or 0),
                    "so_phieu_dang_xu_ly": int(raw_summary["so_phieu_dang_xu_ly"] or 0),
                    "so_phieu_cho_nguoi_dung": int(raw_summary["so_phieu_cho_nguoi_dung"] or 0),
                    "so_phieu_chuyen_kiem_duyet": escalated,
                    "so_phieu_da_dong": closed,
                    "so_phieu_chua_phan_cong": int(raw_summary["so_phieu_chua_phan_cong"] or 0),
                    "ty_le_da_dong_pct": round((closed / total) * 100.0, 2) if total > 0 else 0.0,
                    "ty_le_chuyen_kiem_duyet_pct": (
                        round((escalated / total) * 100.0, 2) if total > 0 else 0.0
                    ),
                    "thoi_gian_xu_ly_tb_gio": SupportStatisticsModel._to_float(
                        raw_summary["thoi_gian_xu_ly_tb_gio"]
                    ),
                    "thoi_gian_phan_hoi_dau_tb_gio": SupportStatisticsModel._to_float(
                        raw_summary["thoi_gian_phan_hoi_dau_tb_gio"]
                    ),
                }

                # 2. Thong ke theo phan loai phieu
                cur.execute(
                    f"""
                    SELECT
                        pt.phan_loai,
                        COUNT(*) AS tong_phieu,
                        COUNT(*) FILTER (WHERE pt.trang_thai = 'Đã đóng') AS so_phieu_da_dong,
                        COUNT(*) FILTER (WHERE pt.trang_thai = 'Chuyển kiểm duyệt') AS so_phieu_chuyen_kiem_duyet,
                        AVG(
                            EXTRACT(EPOCH FROM (pt.ngay_dong - pt.ngay_tao)) / 3600.0
                        ) FILTER (
                            WHERE pt.trang_thai = 'Đã đóng' AND pt.ngay_dong IS NOT NULL
                        ) AS thoi_gian_xu_ly_tb_gio
                    FROM phieu_ho_tro pt
                    {where_clause}
                    GROUP BY pt.phan_loai
                    ORDER BY tong_phieu DESC, pt.phan_loai ASC;
                    """,
                    query_params,
                )
                by_category = []
                for row in cur.fetchall():
                    item = dict(row)
                    item["tong_phieu"] = int(item["tong_phieu"] or 0)
                    item["so_phieu_da_dong"] = int(item["so_phieu_da_dong"] or 0)
                    item["so_phieu_chuyen_kiem_duyet"] = int(
                        item["so_phieu_chuyen_kiem_duyet"] or 0
                    )
                    item["thoi_gian_xu_ly_tb_gio"] = SupportStatisticsModel._to_float(
                        item["thoi_gian_xu_ly_tb_gio"]
                    )
                    by_category.append(item)

                # 3. Hieu suat theo nhan vien phu trach
                cur.execute(
                    f"""
                    SELECT
                        pt.ma_quan_tri_vien_phu_trach,
                        COALESCE(qtv.ten_hien_thi, 'Chưa phân công') AS ten_quan_tri_vien,
                        qtv.email AS email_quan_tri_vien,
                        COUNT(*) AS tong_phieu,
                        COUNT(*) FILTER (WHERE pt.trang_thai = 'Đã đóng') AS so_phieu_da_dong,
                        COUNT(*) FILTER (WHERE pt.trang_thai = 'Chuyển kiểm duyệt') AS so_phieu_chuyen_kiem_duyet,
                        COUNT(*) FILTER (
                            WHERE pt.trang_thai IN ('Mới', 'Đang xử lý', 'Chờ người dùng')
                        ) AS so_phieu_dang_mo,
                        AVG(
                            EXTRACT(EPOCH FROM (pt.ngay_dong - pt.ngay_tao)) / 3600.0
                        ) FILTER (
                            WHERE pt.trang_thai = 'Đã đóng' AND pt.ngay_dong IS NOT NULL
                        ) AS thoi_gian_xu_ly_tb_gio
                    FROM phieu_ho_tro pt
                    LEFT JOIN quan_tri_vien qtv
                      ON qtv.ma_quan_tri_vien = pt.ma_quan_tri_vien_phu_trach
                    {where_clause}
                    GROUP BY pt.ma_quan_tri_vien_phu_trach, qtv.ten_hien_thi, qtv.email
                    ORDER BY tong_phieu DESC, pt.ma_quan_tri_vien_phu_trach ASC NULLS LAST;
                    """,
                    query_params,
                )
                by_agent = []
                for row in cur.fetchall():
                    item = dict(row)
                    item["tong_phieu"] = int(item["tong_phieu"] or 0)
                    item["so_phieu_da_dong"] = int(item["so_phieu_da_dong"] or 0)
                    item["so_phieu_chuyen_kiem_duyet"] = int(
                        item["so_phieu_chuyen_kiem_duyet"] or 0
                    )
                    item["so_phieu_dang_mo"] = int(item["so_phieu_dang_mo"] or 0)
                    item["thoi_gian_xu_ly_tb_gio"] = SupportStatisticsModel._to_float(
                        item["thoi_gian_xu_ly_tb_gio"]
                    )
                    by_agent.append(item)

                # 4. Xu huong tiep nhan / dong phieu theo ngay
                cur.execute(
                    f"""
                    SELECT
                        DATE(pt.ngay_tao) AS ngay,
                        COUNT(*) AS so_phieu_tao,
                        COUNT(*) FILTER (WHERE pt.trang_thai = 'Đã đóng') AS so_phieu_da_dong,
                        COUNT(*) FILTER (WHERE pt.trang_thai = 'Chuyển kiểm duyệt') AS so_phieu_chuyen_kiem_duyet
                    FROM phieu_ho_tro pt
                    {where_clause}
                    GROUP BY DATE(pt.ngay_tao)
                    ORDER BY ngay ASC;
                    """,
                    query_params,
                )
                daily_trend = []
                for row in cur.fetchall():
                    item = dict(row)
                    if item["ngay"] is not None:
                        item["ngay"] = item["ngay"].isoformat()
                    item["so_phieu_tao"] = int(item["so_phieu_tao"] or 0)
                    item["so_phieu_da_dong"] = int(item["so_phieu_da_dong"] or 0)
                    item["so_phieu_chuyen_kiem_duyet"] = int(
                        item["so_phieu_chuyen_kiem_duyet"] or 0
                    )
                    daily_trend.append(item)

                return {
                    "filters": {
                        "date_from": start_date.isoformat() if start_date else None,
                        "date_to": end_date.isoformat() if end_date else None,
                        "assigned_admin_id": assigned_admin_id,
                    },
                    "summary": summary,
                    "by_category": by_category,
                    "by_agent": by_agent,
                    "daily_trend": daily_trend,
                }
        finally:
            conn.close()

    @staticmethod
    def get_ticket_history(
        status: str | None = None,
        category: str | None = None,
        assigned_admin_id: int | None = None,
        user_id: int | None = None,
        date_from: str | date | None = None,
        date_to: str | date | None = None,
        keyword: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict:
        """[MOD-08][HT-03-01] Tra cuu lich su xu ly phieu ho tro kem thoi gian xu ly va ket qua chuyen kiem duyet."""
        if status is not None and status not in SupportStatisticsModel.VALID_STATUSES:
            raise ValueError(f"Trang thai phieu ho tro khong hop le: {status}")
        if category is not None and category not in SupportStatisticsModel.VALID_CATEGORIES:
            raise ValueError(f"Phan loai phieu ho tro khong hop le: {category}")

        start_date = SupportStatisticsModel._parse_date(date_from, "date_from")
        end_date = SupportStatisticsModel._parse_date(date_to, "date_to")
        if start_date and end_date and start_date > end_date:
            raise ValueError("date_from khong duoc lon hon date_to.")

        conditions = []
        params: list = []

        if status is not None:
            conditions.append("pt.trang_thai = %s")
            params.append(status)
        if category is not None:
            conditions.append("pt.phan_loai = %s")
            params.append(category)
        if assigned_admin_id is not None:
            conditions.append("pt.ma_quan_tri_vien_phu_trach = %s")
            params.append(assigned_admin_id)
        if user_id is not None:
            conditions.append("pt.ma_nguoi_dung = %s")
            params.append(user_id)
        if start_date is not None:
            conditions.append("pt.ngay_tao >= %s")
            params.append(start_date)
        if end_date is not None:
            conditions.append("pt.ngay_tao < (%s::date + INTERVAL '1 day')")
            params.append(end_date)
        if keyword is not None and keyword.strip():
            like_kw = f"%{keyword.strip()}%"
            conditions.append(
                "(pt.tieu_de ILIKE %s OR u.ten_hien_thi ILIKE %s OR u.email ILIKE %s)"
            )
            params.extend([like_kw, like_kw, like_kw])

        where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""

        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    f"""
                    SELECT COUNT(*) AS total_count
                    FROM phieu_ho_tro pt
                    JOIN nguoi_dung u
                      ON u.ma_nguoi_dung = pt.ma_nguoi_dung
                    {where_clause};
                    """,
                    tuple(params),
                )
                total_count = int(cur.fetchone()["total_count"] or 0)

                cur.execute(
                    f"""
                    SELECT
                        pt.ma_phieu,
                        pt.ma_nguoi_dung,
                        u.ten_hien_thi AS ten_nguoi_dung,
                        u.email AS email_nguoi_dung,
                        pt.phan_loai,
                        pt.tieu_de,
                        pt.trang_thai,
                        pt.ma_quan_tri_vien_phu_trach,
                        qtv.ten_hien_thi AS ten_quan_tri_vien_phu_trach,
                        pt.ngay_tao,
                        pt.ngay_dong,
                        CASE
                            WHEN pt.ngay_dong IS NOT NULL
                            THEN EXTRACT(EPOCH FROM (pt.ngay_dong - pt.ngay_tao)) / 3600.0
                            ELSE NULL
                        END AS thoi_gian_xu_ly_gio,
                        kn.ma_khieu_nai,
                        kn.trang_thai AS trang_thai_khieu_nai,
                        (
                            SELECT COUNT(*)
                            FROM trao_doi_phieu td
                            WHERE td.ma_phieu = pt.ma_phieu
                        ) AS so_trao_doi,
                        (
                            SELECT MAX(td.ngay_gui)
                            FROM trao_doi_phieu td
                            WHERE td.ma_phieu = pt.ma_phieu
                        ) AS ngay_trao_doi_cuoi
                    FROM phieu_ho_tro pt
                    JOIN nguoi_dung u
                      ON u.ma_nguoi_dung = pt.ma_nguoi_dung
                    LEFT JOIN quan_tri_vien qtv
                      ON qtv.ma_quan_tri_vien = pt.ma_quan_tri_vien_phu_trach
                    LEFT JOIN khieu_nai kn
                      ON kn.ma_phieu_ho_tro_chuyen_tu = pt.ma_phieu
                    {where_clause}
                    ORDER BY COALESCE(pt.ngay_dong, pt.ngay_tao) DESC, pt.ma_phieu DESC
                    LIMIT %s OFFSET %s;
                    """,
                    tuple(params + [limit, offset]),
                )
                items = []
                for row in cur.fetchall():
                    item = dict(row)
                    item["so_trao_doi"] = int(item["so_trao_doi"] or 0)
                    item["thoi_gian_xu_ly_gio"] = SupportStatisticsModel._to_float(
                        item["thoi_gian_xu_ly_gio"]
                    )
                    items.append(item)

                return {
                    "items": items,
                    "total_count": total_count,
                    "limit": limit,
                    "offset": offset,
                }
        finally:
            conn.close()
from psycopg2.extras import RealDictCursor
from core.database import get_db_connection


class HelpCenterModel:
    """[MOD-05][BV-05-01] Xu ly CSDL cho BV-05: Trung tam huong dan (FAQ) va xem dieu khoan/chinh sach hien hanh."""

    VALID_POLICY_TYPES = (
        "Điều khoản",
        "Quyền riêng tư",
        "Quy tắc cộng đồng",
    )

    @staticmethod
    def get_categories() -> list[dict]:
        """[MOD-05][BV-05-01] Lay danh sach danh muc huong dan kem so bai dang hien thi."""
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        dm.ma_danh_muc,
                        dm.ten_danh_muc,
                        dm.thu_tu,
                        COUNT(hd.ma_huong_dan) AS so_bai_huong_dan
                    FROM danh_muc_huong_dan dm
                    LEFT JOIN huong_dan hd
                      ON hd.ma_danh_muc = dm.ma_danh_muc
                     AND hd.trang_thai = 'Hiện'
                    GROUP BY dm.ma_danh_muc, dm.ten_danh_muc, dm.thu_tu
                    ORDER BY dm.thu_tu ASC, dm.ma_danh_muc ASC;
                    """
                )
                return [dict(row) for row in cur.fetchall()]
        finally:
            conn.close()

    @staticmethod
    def get_guides(
        category_code: str | None = None,
        keyword: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict]:
        """[MOD-05][BV-05-01] Lay danh sach bai huong dan dang hien thi (ho tro loc theo danh muc va tu khoa)."""
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                conditions = ["hd.trang_thai = 'Hiện'"]
                params: list = []

                if category_code:
                    conditions.append("hd.ma_danh_muc = %s")
                    params.append(category_code)

                if keyword:
                    like_pattern = f"%{keyword}%"
                    conditions.append("(hd.cau_hoi ILIKE %s OR hd.noi_dung_tra_loi ILIKE %s)")
                    params.extend([like_pattern, like_pattern])

                params.extend([limit, offset])
                where_clause = " AND ".join(conditions)

                cur.execute(
                    f"""
                    SELECT
                        hd.ma_huong_dan,
                        hd.ma_danh_muc,
                        dm.ten_danh_muc,
                        hd.cau_hoi,
                        hd.noi_dung_tra_loi,
                        hd.thu_tu_hien_thi,
                        hd.ngay_cap_nhat
                    FROM huong_dan hd
                    JOIN danh_muc_huong_dan dm
                      ON dm.ma_danh_muc = hd.ma_danh_muc
                    WHERE {where_clause}
                    ORDER BY dm.thu_tu ASC, hd.thu_tu_hien_thi ASC, hd.ma_huong_dan ASC
                    LIMIT %s OFFSET %s;
                    """,
                    tuple(params),
                )
                return [dict(row) for row in cur.fetchall()]
        finally:
            conn.close()

    @staticmethod
    def get_guide_detail(guide_id: int) -> dict | None:
        """[MOD-05][BV-05-01] Xem chi tiet 1 bai huong dan dang hien thi."""
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        hd.ma_huong_dan,
                        hd.ma_danh_muc,
                        dm.ten_danh_muc,
                        hd.cau_hoi,
                        hd.noi_dung_tra_loi,
                        hd.thu_tu_hien_thi,
                        hd.ngay_cap_nhat
                    FROM huong_dan hd
                    JOIN danh_muc_huong_dan dm
                      ON dm.ma_danh_muc = hd.ma_danh_muc
                    WHERE hd.ma_huong_dan = %s
                      AND hd.trang_thai = 'Hiện';
                    """,
                    (guide_id,),
                )
                row = cur.fetchone()
                return dict(row) if row else None
        finally:
            conn.close()

    @staticmethod
    def get_active_policies(policy_type: str | None = None) -> list[dict]:
        """[MOD-05][BV-05-01] Lay danh sach dieu khoan/chinh sach dang co hieu luc (co the loc theo loai_van_ban)."""
        if policy_type is not None and policy_type not in HelpCenterModel.VALID_POLICY_TYPES:
            raise ValueError(f"Loai van ban khong hop le: {policy_type}")

        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                params: list = []
                where_type = ""
                if policy_type is not None:
                    where_type = "AND loai_van_ban = %s"
                    params.append(policy_type)

                cur.execute(
                    f"""
                    SELECT
                        ma_dieu_khoan,
                        loai_van_ban,
                        phien_ban,
                        noi_dung,
                        ngay_hieu_luc,
                        ngay_tao
                    FROM dieu_khoan
                    WHERE trang_thai = 'Hiệu lực'
                    {where_type}
                    ORDER BY loai_van_ban ASC, ngay_hieu_luc DESC NULLS LAST, ma_dieu_khoan DESC;
                    """,
                    tuple(params),
                )
                return [dict(row) for row in cur.fetchall()]
        finally:
            conn.close()

    @staticmethod
    def get_policy_detail(policy_id: int) -> dict | None:
        """[MOD-05][BV-05-01] Xem chi tiet 1 van ban dieu khoan/chinh sach dang co hieu luc."""
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        ma_dieu_khoan,
                        loai_van_ban,
                        phien_ban,
                        noi_dung,
                        ngay_hieu_luc,
                        ngay_tao
                    FROM dieu_khoan
                    WHERE ma_dieu_khoan = %s
                      AND trang_thai = 'Hiệu lực';
                    """,
                    (policy_id,),
                )
                row = cur.fetchone()
                return dict(row) if row else None
        finally:
            conn.close()
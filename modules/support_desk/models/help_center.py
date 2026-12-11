from psycopg2 import IntegrityError
from psycopg2.extras import RealDictCursor
from core.database import get_db_connection


class SupportHelpCenterModel:
    """[MOD-08][HT-04-01] Xu ly CSDL: Quan tri danh muc huong dan va bai viet FAQ."""

    VALID_STATUSES = (
        "Ẩn",
        "Hiện",
    )

    SMALLINT_MIN = -32768
    SMALLINT_MAX = 32767

    @staticmethod
    def _validate_smallint(value, field_name: str) -> int:
        if isinstance(value, bool) or value is None:
            raise ValueError(f"{field_name} phai la so nguyen hop le.")
        try:
            num = int(value)
        except (TypeError, ValueError):
            raise ValueError(f"{field_name} phai la so nguyen hop le.")
        if num < SupportHelpCenterModel.SMALLINT_MIN or num > SupportHelpCenterModel.SMALLINT_MAX:
            raise ValueError(
                f"{field_name} nam ngoai pham vi SMALLINT ({SupportHelpCenterModel.SMALLINT_MIN}..{SupportHelpCenterModel.SMALLINT_MAX})."
            )
        return num

    @staticmethod
    def _validate_category_code(category_code: str) -> str:
        clean_code = (category_code or "").strip()
        if not clean_code or len(clean_code) > 10:
            raise ValueError("ma_danh_muc khong hop le (bat buoc, toi da 10 ky tu).")
        if any(ch.isspace() for ch in clean_code):
            raise ValueError("ma_danh_muc khong duoc chua khoang trang.")
        return clean_code

    # =========================================================================
    # DANH MUC HUONG DAN (danh_muc_huong_dan)
    # =========================================================================

    @staticmethod
    def get_categories() -> list[dict]:
        """Lay toan bo danh muc huong dan kem tong so bai viet va so bai dang Hien."""
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        dm.ma_danh_muc,
                        dm.ten_danh_muc,
                        dm.thu_tu,
                        COUNT(hd.ma_huong_dan) AS so_bai_viet,
                        COUNT(hd.ma_huong_dan) FILTER (WHERE hd.trang_thai = 'Hiện') AS so_bai_viet_hien
                    FROM danh_muc_huong_dan dm
                    LEFT JOIN huong_dan hd
                      ON hd.ma_danh_muc = dm.ma_danh_muc
                    GROUP BY dm.ma_danh_muc, dm.ten_danh_muc, dm.thu_tu
                    ORDER BY dm.thu_tu ASC, dm.ma_danh_muc ASC;
                    """
                )
                return [dict(row) for row in cur.fetchall()]
        finally:
            conn.close()

    @staticmethod
    def create_category(
        category_code: str,
        name: str,
        sort_order: int = 10,
    ) -> dict:
        """Tao moi mot danh muc huong dan."""
        clean_code = SupportHelpCenterModel._validate_category_code(category_code)
        clean_name = (name or "").strip()
        if not clean_name or len(clean_name) > 100:
            raise ValueError("ten_danh_muc khong hop le (bat buoc, toi da 100 ky tu).")
        valid_order = SupportHelpCenterModel._validate_smallint(sort_order, "thu_tu")

        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    INSERT INTO danh_muc_huong_dan (ma_danh_muc, ten_danh_muc, thu_tu)
                    VALUES (%s, %s, %s)
                    RETURNING ma_danh_muc, ten_danh_muc, thu_tu;
                    """,
                    (clean_code, clean_name, valid_order),
                )
                created = dict(cur.fetchone())
            conn.commit()
            return created
        except IntegrityError as e:
            conn.rollback()
            if getattr(e, "pgcode", None) == "23505":
                raise ValueError("Ma danh muc hoac ten danh muc da ton tai.")
            raise
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def update_category(
        category_code: str,
        name: str | None = None,
        sort_order: int | None = None,
    ) -> dict:
        """Cap nhat ten hoac thu tu cua danh muc huong dan."""
        clean_code = SupportHelpCenterModel._validate_category_code(category_code)

        set_clauses = []
        params: list = []

        if name is not None:
            clean_name = name.strip()
            if not clean_name or len(clean_name) > 100:
                raise ValueError("ten_danh_muc khong hop le (1-100 ky tu).")
            set_clauses.append("ten_danh_muc = %s")
            params.append(clean_name)

        if sort_order is not None:
            valid_order = SupportHelpCenterModel._validate_smallint(sort_order, "thu_tu")
            set_clauses.append("thu_tu = %s")
            params.append(valid_order)

        if not set_clauses:
            raise ValueError("Can cung cap it nhat ten_danh_muc hoac thu_tu de cap nhat.")

        params.append(clean_code)

        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    f"""
                    UPDATE danh_muc_huong_dan
                    SET {', '.join(set_clauses)}
                    WHERE ma_danh_muc = %s
                    RETURNING ma_danh_muc, ten_danh_muc, thu_tu;
                    """,
                    tuple(params),
                )
                updated = cur.fetchone()
                if not updated:
                    raise LookupError("Khong tim thay danh muc huong dan.")
                result = dict(updated)
            conn.commit()
            return result
        except IntegrityError as e:
            conn.rollback()
            if getattr(e, "pgcode", None) == "23505":
                raise ValueError("Ten danh muc da ton tai o danh muc khac.")
            raise
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def delete_category(category_code: str) -> dict:
        """Xoa danh muc huong dan (chi cho phep khi khong con bai viet nao thuoc danh muc)."""
        clean_code = SupportHelpCenterModel._validate_category_code(category_code)

        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT ma_danh_muc, ten_danh_muc, thu_tu
                    FROM danh_muc_huong_dan
                    WHERE ma_danh_muc = %s
                    FOR UPDATE;
                    """,
                    (clean_code,),
                )
                existing = cur.fetchone()
                if not existing:
                    raise LookupError("Khong tim thay danh muc huong dan.")

                cur.execute(
                    """
                    SELECT COUNT(*) AS total
                    FROM huong_dan
                    WHERE ma_danh_muc = %s;
                    """,
                    (clean_code,),
                )
                if cur.fetchone()["total"] > 0:
                    raise ValueError(
                        "Khong the xoa danh muc dang chua bai viet huong dan. "
                        "Vui long chuyen hoac xoa bai viet truoc."
                    )

                cur.execute(
                    """
                    DELETE FROM danh_muc_huong_dan
                    WHERE ma_danh_muc = %s
                    RETURNING ma_danh_muc, ten_danh_muc, thu_tu;
                    """,
                    (clean_code,),
                )
                deleted = dict(cur.fetchone())
            conn.commit()
            return deleted
        except IntegrityError as e:
            conn.rollback()
            if getattr(e, "pgcode", None) == "23503":
                raise ValueError("Khong the xoa danh muc dang duoc tham chieu boi bai viet.")
            raise
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # =========================================================================
    # BAI VIET HUONG DAN / FAQ (huong_dan)
    # =========================================================================

    @staticmethod
    def get_articles(
        category_code: str | None = None,
        status: str | None = None,
        keyword: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict]:
        """Lay danh sach bai viet huong dan (bao gom ca An va Hien) phuc vu quan tri MOD-08."""
        if status is not None and status not in SupportHelpCenterModel.VALID_STATUSES:
            raise ValueError(f"Trang thai bai viet khong hop le: {status}")

        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                conditions = []
                params: list = []

                if category_code is not None and category_code.strip():
                    conditions.append("hd.ma_danh_muc = %s")
                    params.append(category_code.strip())

                if status is not None:
                    conditions.append("hd.trang_thai = %s")
                    params.append(status)

                if keyword is not None and keyword.strip():
                    like_kw = f"%{keyword.strip()}%"
                    conditions.append("(hd.cau_hoi ILIKE %s OR hd.noi_dung_tra_loi ILIKE %s)")
                    params.extend([like_kw, like_kw])

                where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
                params.extend([limit, offset])

                cur.execute(
                    f"""
                    SELECT
                        hd.ma_huong_dan,
                        hd.ma_danh_muc,
                        dm.ten_danh_muc,
                        hd.cau_hoi,
                        hd.noi_dung_tra_loi,
                        hd.thu_tu_hien_thi,
                        hd.trang_thai,
                        hd.ma_quan_tri_vien_cap_nhat,
                        qtv.ten_hien_thi AS ten_quan_tri_vien_cap_nhat,
                        hd.ngay_cap_nhat
                    FROM huong_dan hd
                    JOIN danh_muc_huong_dan dm
                      ON dm.ma_danh_muc = hd.ma_danh_muc
                    JOIN quan_tri_vien qtv
                      ON qtv.ma_quan_tri_vien = hd.ma_quan_tri_vien_cap_nhat
                    {where_clause}
                    ORDER BY dm.thu_tu ASC, hd.thu_tu_hien_thi ASC, hd.ma_huong_dan DESC
                    LIMIT %s OFFSET %s;
                    """,
                    tuple(params),
                )
                return [dict(row) for row in cur.fetchall()]
        finally:
            conn.close()

    @staticmethod
    def get_article_detail(article_id: int) -> dict | None:
        """Xem chi tiet mot bai viet huong dan."""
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
                        hd.trang_thai,
                        hd.ma_quan_tri_vien_cap_nhat,
                        qtv.ten_hien_thi AS ten_quan_tri_vien_cap_nhat,
                        hd.ngay_cap_nhat
                    FROM huong_dan hd
                    JOIN danh_muc_huong_dan dm
                      ON dm.ma_danh_muc = hd.ma_danh_muc
                    JOIN quan_tri_vien qtv
                      ON qtv.ma_quan_tri_vien = hd.ma_quan_tri_vien_cap_nhat
                    WHERE hd.ma_huong_dan = %s;
                    """,
                    (article_id,),
                )
                row = cur.fetchone()
                return dict(row) if row else None
        finally:
            conn.close()

    @staticmethod
    def create_article(
        category_code: str,
        question: str,
        answer: str,
        admin_id: int,
        sort_order: int = 0,
        status: str = "Hiện",
    ) -> dict:
        """Tao moi bai viet huong dan / FAQ."""
        clean_code = SupportHelpCenterModel._validate_category_code(category_code)

        clean_question = (question or "").strip()
        if not clean_question or len(clean_question) > 300:
            raise ValueError("cau_hoi khong hop le (bat buoc, toi da 300 ky tu).")

        clean_answer = (answer or "").strip()
        if not clean_answer:
            raise ValueError("noi_dung_tra_loi khong duoc de trong.")

        if status not in SupportHelpCenterModel.VALID_STATUSES:
            raise ValueError("trang_thai phai la 'Ẩn' hoac 'Hiện'.")

        valid_order = SupportHelpCenterModel._validate_smallint(sort_order, "thu_tu_hien_thi")

        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    "SELECT ma_danh_muc FROM danh_muc_huong_dan WHERE ma_danh_muc = %s;",
                    (clean_code,),
                )
                if not cur.fetchone():
                    raise LookupError(f"Khong tim thay danh muc huong dan '{clean_code}'.")

                cur.execute(
                    """
                    INSERT INTO huong_dan (
                        ma_danh_muc,
                        cau_hoi,
                        noi_dung_tra_loi,
                        thu_tu_hien_thi,
                        trang_thai,
                        ma_quan_tri_vien_cap_nhat
                    )
                    VALUES (%s, %s, %s, %s, %s, %s)
                    RETURNING
                        ma_huong_dan,
                        ma_danh_muc,
                        cau_hoi,
                        noi_dung_tra_loi,
                        thu_tu_hien_thi,
                        trang_thai,
                        ma_quan_tri_vien_cap_nhat,
                        ngay_cap_nhat;
                    """,
                    (clean_code, clean_question, clean_answer, valid_order, status, admin_id),
                )
                created = dict(cur.fetchone())
            conn.commit()
            return created
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def update_article(
        article_id: int,
        admin_id: int,
        category_code: str | None = None,
        question: str | None = None,
        answer: str | None = None,
        sort_order: int | None = None,
        status: str | None = None,
    ) -> dict:
        """Cap nhat noi dung, thu tu, danh muc hoac trang thai An/Hien cua bai viet."""
        set_clauses = []
        params: list = []

        if category_code is not None:
            clean_code = SupportHelpCenterModel._validate_category_code(category_code)
            set_clauses.append("ma_danh_muc = %s")
            params.append(clean_code)
        else:
            clean_code = None

        if question is not None:
            clean_question = question.strip()
            if not clean_question or len(clean_question) > 300:
                raise ValueError("cau_hoi khong hop le (1-300 ky tu).")
            set_clauses.append("cau_hoi = %s")
            params.append(clean_question)

        if answer is not None:
            clean_answer = answer.strip()
            if not clean_answer:
                raise ValueError("noi_dung_tra_loi khong duoc de trong.")
            set_clauses.append("noi_dung_tra_loi = %s")
            params.append(clean_answer)

        if sort_order is not None:
            valid_order = SupportHelpCenterModel._validate_smallint(sort_order, "thu_tu_hien_thi")
            set_clauses.append("thu_tu_hien_thi = %s")
            params.append(valid_order)

        if status is not None:
            if status not in SupportHelpCenterModel.VALID_STATUSES:
                raise ValueError("trang_thai phai la 'Ẩn' hoac 'Hiện'.")
            set_clauses.append("trang_thai = %s")
            params.append(status)

        if not set_clauses:
            raise ValueError("Can cung cap it nhat mot truong de cap nhat bai viet.")

        set_clauses.append("ma_quan_tri_vien_cap_nhat = %s")
        params.append(admin_id)
        set_clauses.append("ngay_cap_nhat = CURRENT_TIMESTAMP")
        params.append(article_id)

        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                if clean_code is not None:
                    cur.execute(
                        "SELECT ma_danh_muc FROM danh_muc_huong_dan WHERE ma_danh_muc = %s;",
                        (clean_code,),
                    )
                    if not cur.fetchone():
                        raise LookupError(f"Khong tim thay danh muc huong dan '{clean_code}'.")

                cur.execute(
                    f"""
                    UPDATE huong_dan
                    SET {', '.join(set_clauses)}
                    WHERE ma_huong_dan = %s
                    RETURNING
                        ma_huong_dan,
                        ma_danh_muc,
                        cau_hoi,
                        noi_dung_tra_loi,
                        thu_tu_hien_thi,
                        trang_thai,
                        ma_quan_tri_vien_cap_nhat,
                        ngay_cap_nhat;
                    """,
                    tuple(params),
                )
                updated = cur.fetchone()
                if not updated:
                    raise LookupError("Khong tim thay bai viet huong dan.")
                result = dict(updated)
            conn.commit()
            return result
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def delete_article(article_id: int) -> dict:
        """Xoa bai viet huong dan."""
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    DELETE FROM huong_dan
                    WHERE ma_huong_dan = %s
                    RETURNING
                        ma_huong_dan,
                        ma_danh_muc,
                        cau_hoi,
                        trang_thai;
                    """,
                    (article_id,),
                )
                deleted = cur.fetchone()
                if not deleted:
                    raise LookupError("Khong tim thay bai viet huong dan.")
                result = dict(deleted)
            conn.commit()
            return result
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
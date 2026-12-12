from psycopg2.extras import RealDictCursor
from core.database import get_db_connection


class TicketModel:
    """[MOD-05][BV-04-01] Xu ly CSDL cho BV-04-01: Tao, theo doi va phan hoi phieu ho tro."""

    VALID_CATEGORIES = (
        "Hỗ trợ kỹ thuật",
        "Thắc mắc tài khoản",
        "Khiếu nại chế tài",
    )

    VALID_STATUSES = (
        "Mới",
        "Đang xử lý",
        "Chờ người dùng",
        "Chuyển kiểm duyệt",
        "Đã đóng",
    )

    @staticmethod
    def _validate_attachments(attachments: list[dict] | None) -> list[tuple[str, str, str, int]]:
        validated = []
        for item in attachments or []:
            if not isinstance(item, dict):
                raise ValueError("Moi tep dinh kem phai la doi tuong JSON.")

            file_name = (item.get("ten_tep") or "").strip()
            file_path = (item.get("duong_dan_tep") or "").strip()
            file_type = (item.get("loai_tep") or "").strip()
            raw_size = item.get("dung_luong_kb")

            if not file_name or len(file_name) > 150:
                raise ValueError("ten_tep khong hop le (bat buoc, toi da 150 ky tu).")
            if not file_path or len(file_path) > 255:
                raise ValueError("duong_dan_tep khong hop le (bat buoc, toi da 255 ky tu).")
            if not file_type or len(file_type) > 10:
                raise ValueError("loai_tep khong hop le (bat buoc, toi da 10 ky tu).")

            try:
                size_kb = int(raw_size)
            except (TypeError, ValueError):
                raise ValueError("dung_luong_kb phai la so nguyen duong.")
            if size_kb <= 0:
                raise ValueError("dung_luong_kb phai lon hon 0.")

            validated.append((file_name, file_path, file_type, size_kb))
        return validated

    @staticmethod
    def create_ticket(
        user_id: int,
        category: str,
        title: str,
        content: str,
        attachments: list[dict] | None = None,
    ) -> dict:
        """[MOD-05][BV-04-01] Tao phieu ho tro moi kem tin nhan dau tien va tep dinh kem (neu co)."""
        if not user_id:
            raise ValueError("Thieu ma nguoi dung.")
        if category not in TicketModel.VALID_CATEGORIES:
            raise ValueError(f"Phan loai phieu khong hop le: {category}")

        clean_title = (title or "").strip()
        if not clean_title or len(clean_title) > 200:
            raise ValueError("Tieu de khong hop le (bat buoc, toi da 200 ky tu).")

        clean_content = (content or "").strip()
        if not clean_content or len(clean_content) > 2000:
            raise ValueError("Noi dung khong hop le (bat buoc, toi da 2000 ky tu).")

        validated_files = TicketModel._validate_attachments(attachments)

        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                # 1. Kiem tra nguoi dung ton tai
                cur.execute(
                    "SELECT ma_nguoi_dung FROM nguoi_dung WHERE ma_nguoi_dung = %s;",
                    (user_id,),
                )
                if not cur.fetchone():
                    raise ValueError("Nguoi dung khong ton tai.")

                # 2. Tao phieu ho tro (trang_thai mac dinh 'Mới')
                cur.execute(
                    """
                    INSERT INTO phieu_ho_tro (ma_nguoi_dung, phan_loai, tieu_de)
                    VALUES (%s, %s, %s)
                    RETURNING
                        ma_phieu,
                        ma_nguoi_dung,
                        phan_loai,
                        tieu_de,
                        trang_thai,
                        ma_quan_tri_vien_phu_trach,
                        ngay_tao,
                        ngay_dong;
                    """,
                    (user_id, category, clean_title),
                )
                ticket = dict(cur.fetchone())
                ticket_id = ticket["ma_phieu"]

                # 3. Luu noi dung tin nhan mo dau vao bang trao_doi_phieu
                cur.execute(
                    """
                    INSERT INTO trao_doi_phieu (ma_phieu, ma_nguoi_dung, ma_quan_tri_vien, noi_dung)
                    VALUES (%s, %s, NULL, %s)
                    RETURNING
                        ma_trao_doi,
                        ma_phieu,
                        ma_nguoi_dung,
                        ma_quan_tri_vien,
                        noi_dung,
                        ngay_gui;
                    """,
                    (ticket_id, user_id, clean_content),
                )
                first_message = dict(cur.fetchone())
                message_id = first_message["ma_trao_doi"]

                # 4. Luu tep dinh kem gan voi tin nhan dau tien (ma_khieu_nai = NULL)
                saved_attachments = []
                for file_name, file_path, file_type, size_kb in validated_files:
                    cur.execute(
                        """
                        INSERT INTO tep_dinh_kem (
                            ma_trao_doi,
                            ma_khieu_nai,
                            ten_tep,
                            duong_dan_tep,
                            loai_tep,
                            dung_luong_kb
                        )
                        VALUES (%s, NULL, %s, %s, %s, %s)
                        RETURNING
                            ma_tep,
                            ma_trao_doi,
                            ten_tep,
                            duong_dan_tep,
                            loai_tep,
                            dung_luong_kb;
                        """,
                        (message_id, file_name, file_path, file_type, size_kb),
                    )
                    saved_attachments.append(dict(cur.fetchone()))

            conn.commit()
            return {
                "ticket": ticket,
                "first_message": first_message,
                "attachments": saved_attachments,
            }
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def get_user_tickets(
        user_id: int,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict]:
        """[MOD-05][BV-04-01] Lay danh sach phieu ho tro cua nguoi dung (co the loc theo trang_thai)."""
        if status is not None and status not in TicketModel.VALID_STATUSES:
            raise ValueError(f"Trang thai phieu khong hop le: {status}")

        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                params: list = [user_id]
                where_status = ""
                if status is not None:
                    where_status = "AND p.trang_thai = %s"
                    params.append(status)
                params.extend([limit, offset])

                cur.execute(
                    f"""
                    SELECT
                        p.ma_phieu,
                        p.phan_loai,
                        p.tieu_de,
                        p.trang_thai,
                        p.ma_quan_tri_vien_phu_trach,
                        p.ngay_tao,
                        p.ngay_dong,
                        (
                            SELECT COUNT(*)
                            FROM trao_doi_phieu td
                            WHERE td.ma_phieu = p.ma_phieu
                        ) AS so_trao_doi
                    FROM phieu_ho_tro p
                    WHERE p.ma_nguoi_dung = %s
                    {where_status}
                    ORDER BY p.ngay_tao DESC
                    LIMIT %s OFFSET %s;
                    """,
                    tuple(params),
                )
                return [dict(row) for row in cur.fetchall()]
        finally:
            conn.close()

    @staticmethod
    def get_ticket_detail(user_id: int, ticket_id: int) -> dict | None:
        """[MOD-05][BV-04-01] Xem chi tiet 1 phieu ho tro cua chinh nguoi dung kem lich su trao doi va tep dinh kem."""
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        ma_phieu,
                        ma_nguoi_dung,
                        phan_loai,
                        tieu_de,
                        trang_thai,
                        ma_quan_tri_vien_phu_trach,
                        ngay_tao,
                        ngay_dong
                    FROM phieu_ho_tro
                    WHERE ma_phieu = %s AND ma_nguoi_dung = %s;
                    """,
                    (ticket_id, user_id),
                )
                ticket = cur.fetchone()
                if not ticket:
                    return None

                cur.execute(
                    """
                    SELECT
                        ma_trao_doi,
                        ma_phieu,
                        ma_nguoi_dung,
                        ma_quan_tri_vien,
                        noi_dung,
                        ngay_gui
                    FROM trao_doi_phieu
                    WHERE ma_phieu = %s
                    ORDER BY ngay_gui ASC, ma_trao_doi ASC;
                    """,
                    (ticket_id,),
                )
                messages = [dict(row) for row in cur.fetchall()]

                cur.execute(
                    """
                    SELECT
                        t.ma_tep,
                        t.ma_trao_doi,
                        t.ten_tep,
                        t.duong_dan_tep,
                        t.loai_tep,
                        t.dung_luong_kb
                    FROM tep_dinh_kem t
                    JOIN trao_doi_phieu td ON td.ma_trao_doi = t.ma_trao_doi
                    WHERE td.ma_phieu = %s
                    ORDER BY t.ma_tep ASC;
                    """,
                    (ticket_id,),
                )
                attachments_by_msg: dict[int, list[dict]] = {}
                for row in cur.fetchall():
                    att = dict(row)
                    attachments_by_msg.setdefault(att["ma_trao_doi"], []).append(att)

                for msg in messages:
                    msg["tep_dinh_kem"] = attachments_by_msg.get(msg["ma_trao_doi"], [])

                return {"ticket": dict(ticket), "messages": messages}
        finally:
            conn.close()

    @staticmethod
    def add_user_reply(
        user_id: int,
        ticket_id: int,
        content: str,
        attachments: list[dict] | None = None,
    ) -> dict:
        """[MOD-05][BV-04-01] Nguoi dung gui them phan hoi trong phieu ho tro dang mo."""
        clean_content = (content or "").strip()
        if not clean_content or len(clean_content) > 2000:
            raise ValueError("Noi dung phan hoi khong hop le (bat buoc, toi da 2000 ky tu).")

        validated_files = TicketModel._validate_attachments(attachments)

        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT ma_phieu, trang_thai
                    FROM phieu_ho_tro
                    WHERE ma_phieu = %s AND ma_nguoi_dung = %s;
                    """,
                    (ticket_id, user_id),
                )
                ticket = cur.fetchone()
                if not ticket:
                    raise LookupError("Khong tim thay phieu ho tro.")
                if ticket["trang_thai"] == "Đã đóng":
                    raise ValueError("Phieu ho tro da dong, khong the gui them phan hoi.")

                cur.execute(
                    """
                    INSERT INTO trao_doi_phieu (ma_phieu, ma_nguoi_dung, ma_quan_tri_vien, noi_dung)
                    VALUES (%s, %s, NULL, %s)
                    RETURNING
                        ma_trao_doi,
                        ma_phieu,
                        ma_nguoi_dung,
                        ma_quan_tri_vien,
                        noi_dung,
                        ngay_gui;
                    """,
                    (ticket_id, user_id, clean_content),
                )
                saved_message = dict(cur.fetchone())
                message_id = saved_message["ma_trao_doi"]

                saved_attachments = []
                for file_name, file_path, file_type, size_kb in validated_files:
                    cur.execute(
                        """
                        INSERT INTO tep_dinh_kem (
                            ma_trao_doi,
                            ma_khieu_nai,
                            ten_tep,
                            duong_dan_tep,
                            loai_tep,
                            dung_luong_kb
                        )
                        VALUES (%s, NULL, %s, %s, %s, %s)
                        RETURNING
                            ma_tep,
                            ma_trao_doi,
                            ten_tep,
                            duong_dan_tep,
                            loai_tep,
                            dung_luong_kb;
                        """,
                        (message_id, file_name, file_path, file_type, size_kb),
                    )
                    saved_attachments.append(dict(cur.fetchone()))

                # Neu phieu dang o trang thai 'Chờ người dùng', chuyen lai 'Đang xử lý'
                new_status = ticket["trang_thai"]
                if ticket["trang_thai"] == "Chờ người dùng":
                    cur.execute(
                        """
                        UPDATE phieu_ho_tro
                        SET trang_thai = 'Đang xử lý'
                        WHERE ma_phieu = %s;
                        """,
                        (ticket_id,),
                    )
                    new_status = "Đang xử lý"

            conn.commit()
            return {
                "reply": saved_message,
                "attachments": saved_attachments,
                "trang_thai": new_status,
            }
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
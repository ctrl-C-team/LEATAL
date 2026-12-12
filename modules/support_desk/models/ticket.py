from psycopg2.extras import RealDictCursor
from core.database import get_db_connection


class SupportTicketModel:
    """[MOD-08][HT-01-01][HT-02-01] Xu ly CSDL cho MOD-08: Hang doi phieu ho tro, trao doi, dong phieu va chuyen kiem duyet."""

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

    REPLY_NEXT_STATUSES = (
        "Đang xử lý",
        "Chờ người dùng",
        "Đã đóng",
    )

    MANUAL_UPDATE_STATUSES = (
        "Đang xử lý",
        "Chờ người dùng",
        "Đã đóng",
    )

    APPEALABLE_MEASURES = (
        "Nhắc nhở",
        "Cảnh cáo",
        "Hạn chế ghép",
        "Tạm khóa",
        "Khóa vĩnh viễn",
    )

    @staticmethod
    def _validate_attachments(attachments: list[dict] | None) -> list[dict]:
        if attachments is None:
            return []
        if not isinstance(attachments, list):
            raise ValueError("attachments phai la danh sach cac tep dinh kem.")
        if len(attachments) > 5:
            raise ValueError("Toi da 5 tep dinh kem cho moi luot phan hoi.")

        cleaned = []
        for idx, item in enumerate(attachments, start=1):
            if not isinstance(item, dict):
                raise ValueError(f"Tep dinh kem thu {idx} khong hop le.")

            file_name = (item.get("ten_tep") or item.get("file_name") or "").strip()
            file_path = (item.get("duong_dan_tep") or item.get("file_path") or "").strip()
            file_type = (item.get("loai_tep") or item.get("file_type") or "").strip()
            raw_size = item.get("dung_luong_kb", item.get("size_kb"))

            if not file_name or len(file_name) > 150:
                raise ValueError(f"ten_tep cua tep thu {idx} khong hop le (1-150 ky tu).")
            if not file_path or len(file_path) > 255:
                raise ValueError(f"duong_dan_tep cua tep thu {idx} khong hop le (1-255 ky tu).")
            if not file_type or len(file_type) > 10:
                raise ValueError(f"loai_tep cua tep thu {idx} khong hop le (1-10 ky tu).")
            if isinstance(raw_size, bool) or raw_size is None:
                raise ValueError(f"dung_luong_kb cua tep thu {idx} khong hop le.")
            try:
                size_kb = int(raw_size)
            except (TypeError, ValueError):
                raise ValueError(f"dung_luong_kb cua tep thu {idx} phai la so nguyen.")
            if size_kb <= 0:
                raise ValueError(f"dung_luong_kb cua tep thu {idx} phai lon hon 0.")

            cleaned.append(
                {
                    "ten_tep": file_name,
                    "duong_dan_tep": file_path,
                    "loai_tep": file_type,
                    "dung_luong_kb": size_kb,
                }
            )
        return cleaned

    @staticmethod
    def get_ticket_queue(
        status: str | None = None,
        category: str | None = None,
        assigned_admin_id: int | None = None,
        unassigned_only: bool = False,
        has_new_reply: bool = False,
        keyword: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict]:
        """[MOD-08][HT-01-01] Lay hang doi phieu ho tro, uu tien trang thai va phieu co phan hoi moi tu nguoi dung."""
        if status is not None and status not in SupportTicketModel.VALID_STATUSES:
            raise ValueError(f"Trang thai phieu ho tro khong hop le: {status}")
        if category is not None and category not in SupportTicketModel.VALID_CATEGORIES:
            raise ValueError(f"Phan loai phieu ho tro khong hop le: {category}")

        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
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
                elif unassigned_only:
                    conditions.append("pt.ma_quan_tri_vien_phu_trach IS NULL")
                if has_new_reply:
                    conditions.append(
                        "pt.trang_thai IN ('Mới', 'Đang xử lý', 'Chờ người dùng') "
                        "AND last_msg.ma_nguoi_dung IS NOT NULL"
                    )
                if keyword is not None and keyword.strip():
                    conditions.append("pt.tieu_de ILIKE %s")
                    params.append(f"%{keyword.strip()}%")

                where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
                params.extend([limit, offset])

                cur.execute(
                    f"""
                    SELECT
                        pt.ma_phieu,
                        pt.ma_nguoi_dung,
                        u.ten_hien_thi AS ten_nguoi_dung,
                        u.email AS email_nguoi_dung,
                        u.trang_thai_tai_khoan,
                        pt.phan_loai,
                        pt.tieu_de,
                        pt.trang_thai,
                        pt.ma_quan_tri_vien_phu_trach,
                        qtv.ten_hien_thi AS ten_quan_tri_vien_phu_trach,
                        pt.ngay_tao,
                        pt.ngay_dong,
                        kn.ma_khieu_nai,
                        kn.trang_thai AS trang_thai_khieu_nai,
                        (
                            SELECT COUNT(*)
                            FROM trao_doi_phieu td
                            WHERE td.ma_phieu = pt.ma_phieu
                        ) AS so_trao_doi,
                        last_msg.ma_trao_doi AS ma_trao_doi_cuoi,
                        last_msg.ngay_gui AS ngay_trao_doi_cuoi,
                        CASE
                            WHEN last_msg.ma_nguoi_dung IS NOT NULL THEN 'nguoi_dung'
                            WHEN last_msg.ma_quan_tri_vien IS NOT NULL THEN 'quan_tri_vien'
                            ELSE NULL
                        END AS nguoi_gui_cuoi,
                        LEFT(last_msg.noi_dung, 200) AS noi_dung_trao_doi_cuoi,
                        (
                            pt.trang_thai IN ('Mới', 'Đang xử lý', 'Chờ người dùng')
                            AND last_msg.ma_nguoi_dung IS NOT NULL
                        ) AS co_phan_hoi_moi
                    FROM phieu_ho_tro pt
                    JOIN nguoi_dung u
                      ON u.ma_nguoi_dung = pt.ma_nguoi_dung
                    LEFT JOIN quan_tri_vien qtv
                      ON qtv.ma_quan_tri_vien = pt.ma_quan_tri_vien_phu_trach
                    LEFT JOIN khieu_nai kn
                      ON kn.ma_phieu_ho_tro_chuyen_tu = pt.ma_phieu
                    LEFT JOIN LATERAL (
                        SELECT
                            td.ma_trao_doi,
                            td.ma_nguoi_dung,
                            td.ma_quan_tri_vien,
                            td.noi_dung,
                            td.ngay_gui
                        FROM trao_doi_phieu td
                        WHERE td.ma_phieu = pt.ma_phieu
                        ORDER BY td.ngay_gui DESC, td.ma_trao_doi DESC
                        LIMIT 1
                    ) last_msg ON TRUE
                    {where_clause}
                    ORDER BY
                        CASE pt.trang_thai
                            WHEN 'Mới' THEN 1
                            WHEN 'Đang xử lý' THEN 2
                            WHEN 'Chờ người dùng' THEN 3
                            WHEN 'Chuyển kiểm duyệt' THEN 4
                            ELSE 5
                        END ASC,
                        (
                            pt.trang_thai IN ('Mới', 'Đang xử lý', 'Chờ người dùng')
                            AND last_msg.ma_nguoi_dung IS NOT NULL
                        ) DESC,
                        pt.ngay_tao ASC
                    LIMIT %s OFFSET %s;
                    """,
                    tuple(params),
                )
                return [dict(row) for row in cur.fetchall()]
        finally:
            conn.close()

    @staticmethod
    def get_new_reply_notifications(
        assigned_admin_id: int | None = None,
        include_unassigned: bool = True,
        limit: int = 50,
        offset: int = 0,
    ) -> dict:
        """[MOD-08][HT-01-01] Lay danh sach phieu dang mo co phan hoi moi nhat tu nguoi dung cho nhan vien ho tro."""
        conditions = [
            "pt.trang_thai IN ('Mới', 'Đang xử lý', 'Chờ người dùng')",
            "last_msg.ma_nguoi_dung IS NOT NULL",
        ]
        params: list = []

        if assigned_admin_id is not None:
            if include_unassigned:
                conditions.append(
                    "(pt.ma_quan_tri_vien_phu_trach = %s OR pt.ma_quan_tri_vien_phu_trach IS NULL)"
                )
            else:
                conditions.append("pt.ma_quan_tri_vien_phu_trach = %s")
            params.append(assigned_admin_id)

        where_clause = f"WHERE {' AND '.join(conditions)}"

        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    f"""
                    SELECT COUNT(*) AS total_count
                    FROM phieu_ho_tro pt
                    JOIN LATERAL (
                        SELECT td.ma_trao_doi, td.ma_nguoi_dung, td.ngay_gui
                        FROM trao_doi_phieu td
                        WHERE td.ma_phieu = pt.ma_phieu
                        ORDER BY td.ngay_gui DESC, td.ma_trao_doi DESC
                        LIMIT 1
                    ) last_msg ON TRUE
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
                        last_msg.ma_trao_doi AS ma_trao_doi_cuoi,
                        last_msg.ngay_gui AS ngay_phan_hoi_moi,
                        LEFT(last_msg.noi_dung, 200) AS noi_dung_phan_hoi_moi
                    FROM phieu_ho_tro pt
                    JOIN nguoi_dung u
                      ON u.ma_nguoi_dung = pt.ma_nguoi_dung
                    LEFT JOIN quan_tri_vien qtv
                      ON qtv.ma_quan_tri_vien = pt.ma_quan_tri_vien_phu_trach
                    JOIN LATERAL (
                        SELECT
                            td.ma_trao_doi,
                            td.ma_nguoi_dung,
                            td.noi_dung,
                            td.ngay_gui
                        FROM trao_doi_phieu td
                        WHERE td.ma_phieu = pt.ma_phieu
                        ORDER BY td.ngay_gui DESC, td.ma_trao_doi DESC
                        LIMIT 1
                    ) last_msg ON TRUE
                    {where_clause}
                    ORDER BY last_msg.ngay_gui DESC, pt.ma_phieu DESC
                    LIMIT %s OFFSET %s;
                    """,
                    tuple(params + [limit, offset]),
                )
                items = [dict(row) for row in cur.fetchall()]
                return {
                    "items": items,
                    "total_new_replies": total_count,
                    "limit": limit,
                    "offset": offset,
                }
        finally:
            conn.close()

    @staticmethod
    def get_ticket_detail(ticket_id: int) -> dict | None:
        """[MOD-08][HT-01-01] Xem chi tiet 1 phieu ho tro kem lich su trao doi, tep dinh kem va che tai gan day cua nguoi dung."""
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        pt.ma_phieu,
                        pt.ma_nguoi_dung,
                        u.ten_hien_thi AS ten_nguoi_dung,
                        u.email AS email_nguoi_dung,
                        u.trang_thai_tai_khoan,
                        pt.phan_loai,
                        pt.tieu_de,
                        pt.trang_thai,
                        pt.ma_quan_tri_vien_phu_trach,
                        qtv.ten_hien_thi AS ten_quan_tri_vien_phu_trach,
                        pt.ngay_tao,
                        pt.ngay_dong,
                        kn.ma_khieu_nai,
                        kn.ma_nhat_ky_bi_khieu_nai,
                        kn.trang_thai AS trang_thai_khieu_nai,
                        kn.quyet_dinh AS quyet_dinh_khieu_nai
                    FROM phieu_ho_tro pt
                    JOIN nguoi_dung u
                      ON u.ma_nguoi_dung = pt.ma_nguoi_dung
                    LEFT JOIN quan_tri_vien qtv
                      ON qtv.ma_quan_tri_vien = pt.ma_quan_tri_vien_phu_trach
                    LEFT JOIN khieu_nai kn
                      ON kn.ma_phieu_ho_tro_chuyen_tu = pt.ma_phieu
                    WHERE pt.ma_phieu = %s;
                    """,
                    (ticket_id,),
                )
                ticket = cur.fetchone()
                if not ticket:
                    return None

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
                    (ticket_id,),
                )
                messages = [dict(row) for row in cur.fetchall()]

                message_ids = [m["ma_trao_doi"] for m in messages]
                attachments_by_msg: dict[int, list[dict]] = {}
                if message_ids:
                    cur.execute(
                        """
                        SELECT
                            ma_tep,
                            ma_trao_doi,
                            ten_tep,
                            duong_dan_tep,
                            loai_tep,
                            dung_luong_kb
                        FROM tep_dinh_kem
                        WHERE ma_trao_doi = ANY(%s)
                        ORDER BY ma_tep ASC;
                        """,
                        (message_ids,),
                    )
                    for row in cur.fetchall():
                        att = dict(row)
                        attachments_by_msg.setdefault(att["ma_trao_doi"], []).append(att)

                for msg in messages:
                    msg["attachments"] = attachments_by_msg.get(msg["ma_trao_doi"], [])

                cur.execute(
                    """
                    SELECT
                        nk.ma_nhat_ky,
                        nk.ma_bao_cao,
                        nk.bien_phap,
                        nk.ngay_het_han,
                        nk.ly_do,
                        nk.ngay_xu_ly
                    FROM nhat_ky_kiem_duyet nk
                    WHERE nk.ma_tai_khoan_bi_xu_ly = %s
                    ORDER BY nk.ngay_xu_ly DESC
                    LIMIT 10;
                    """,
                    (ticket["ma_nguoi_dung"],),
                )
                recent_sanctions = [dict(row) for row in cur.fetchall()]

                return {
                    "ticket": dict(ticket),
                    "messages": messages,
                    "recent_sanctions": recent_sanctions,
                }
        finally:
            conn.close()

    @staticmethod
    def claim_ticket(ticket_id: int, admin_id: int, is_super_admin: bool = False) -> dict:
        """[MOD-08][HT-02-01] Nhan phu trach phieu ho tro ('Mới' -> 'Đang xử lý')."""
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        ma_phieu,
                        ma_nguoi_dung,
                        trang_thai,
                        ma_quan_tri_vien_phu_trach
                    FROM phieu_ho_tro
                    WHERE ma_phieu = %s
                    FOR UPDATE;
                    """,
                    (ticket_id,),
                )
                ticket = cur.fetchone()
                if not ticket:
                    raise LookupError("Khong tim thay phieu ho tro.")

                if ticket["trang_thai"] == "Đã đóng":
                    raise ValueError("Phieu ho tro nay da dong, khong the nhan xu ly.")
                if ticket["trang_thai"] == "Chuyển kiểm duyệt":
                    raise ValueError(
                        "Phieu ho tro nay da duoc chuyen sang bo phan kiem duyet (MOD-06)."
                    )

                if (
                    ticket["ma_quan_tri_vien_phu_trach"] is not None
                    and ticket["ma_quan_tri_vien_phu_trach"] != admin_id
                    and not is_super_admin
                ):
                    raise PermissionError("Phieu ho tro nay da co nhan vien khac phu trach.")

                next_status = (
                    "Đang xử lý" if ticket["trang_thai"] == "Mới" else ticket["trang_thai"]
                )

                cur.execute(
                    """
                    UPDATE phieu_ho_tro
                    SET trang_thai = %s,
                        ma_quan_tri_vien_phu_trach = %s
                    WHERE ma_phieu = %s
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
                    (next_status, admin_id, ticket_id),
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
    def reply_ticket(
        ticket_id: int,
        admin_id: int,
        is_super_admin: bool,
        content: str,
        next_status: str = "Chờ người dùng",
        attachments: list[dict] | None = None,
    ) -> dict:
        """[MOD-08][HT-02-01] Phan hoi phieu ho tro, luu tep dinh kem (neu co) va cap nhat trang thai phieu."""
        clean_content = (content or "").strip()
        if not clean_content or len(clean_content) > 2000:
            raise ValueError("Noi dung phan hoi khong hop le (bat buoc, toi da 2000 ky tu).")

        if next_status not in SupportTicketModel.REPLY_NEXT_STATUSES:
            raise ValueError(
                "Trang thai sau khi phan hoi phai la 'Đang xử lý', 'Chờ người dùng' hoac 'Đã đóng'."
            )

        cleaned_attachments = SupportTicketModel._validate_attachments(attachments)

        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        ma_phieu,
                        ma_nguoi_dung,
                        trang_thai,
                        ma_quan_tri_vien_phu_trach
                    FROM phieu_ho_tro
                    WHERE ma_phieu = %s
                    FOR UPDATE;
                    """,
                    (ticket_id,),
                )
                ticket = cur.fetchone()
                if not ticket:
                    raise LookupError("Khong tim thay phieu ho tro.")

                if ticket["trang_thai"] == "Đã đóng":
                    raise ValueError("Phieu ho tro nay da dong, vui long mo lai truoc khi phan hoi.")
                if ticket["trang_thai"] == "Chuyển kiểm duyệt":
                    raise ValueError(
                        "Phieu ho tro dang do bo phan kiem duyet (MOD-06) giai quyet khieu nai."
                    )

                if (
                    ticket["ma_quan_tri_vien_phu_trach"] is not None
                    and ticket["ma_quan_tri_vien_phu_trach"] != admin_id
                    and not is_super_admin
                ):
                    raise PermissionError("Phieu ho tro nay dang do nhan vien khac phu trach.")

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
                    (ticket_id, admin_id, clean_content),
                )
                message = dict(cur.fetchone())

                saved_attachments = []
                for att in cleaned_attachments:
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
                        (
                            message["ma_trao_doi"],
                            att["ten_tep"],
                            att["duong_dan_tep"],
                            att["loai_tep"],
                            att["dung_luong_kb"],
                        ),
                    )
                    saved_attachments.append(dict(cur.fetchone()))

                message["attachments"] = saved_attachments

                if next_status == "Đã đóng":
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
                            phan_loai,
                            tieu_de,
                            trang_thai,
                            ma_quan_tri_vien_phu_trach,
                            ngay_tao,
                            ngay_dong;
                        """,
                        (admin_id, ticket_id),
                    )
                else:
                    cur.execute(
                        """
                        UPDATE phieu_ho_tro
                        SET trang_thai = %s,
                            ma_quan_tri_vien_phu_trach = COALESCE(ma_quan_tri_vien_phu_trach, %s)
                        WHERE ma_phieu = %s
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
                        (next_status, admin_id, ticket_id),
                    )
                updated_ticket = dict(cur.fetchone())

            conn.commit()
            return {
                "ticket": updated_ticket,
                "reply": message,
            }
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def update_ticket_status(
        ticket_id: int,
        admin_id: int,
        is_super_admin: bool,
        new_status: str,
        note: str | None = None,
    ) -> dict:
        """[MOD-08][HT-02-01] Cap nhat trang thai phieu ('Đang xử lý', 'Chờ người dùng', 'Đã đóng') hoac mo lai phieu."""
        if new_status not in SupportTicketModel.MANUAL_UPDATE_STATUSES:
            raise ValueError(
                "Trang thai cap nhat khong hop le (chon 'Đang xử lý', 'Chờ người dùng' hoac 'Đã đóng'). "
                "De chuyen kiem duyet, vui long dung API escalate."
            )

        clean_note = (note or "").strip() if note is not None else ""
        if len(clean_note) > 2000:
            raise ValueError("Ghi chu trao doi toi da 2000 ky tu.")

        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        ma_phieu,
                        ma_nguoi_dung,
                        trang_thai,
                        ma_quan_tri_vien_phu_trach
                    FROM phieu_ho_tro
                    WHERE ma_phieu = %s
                    FOR UPDATE;
                    """,
                    (ticket_id,),
                )
                ticket = cur.fetchone()
                if not ticket:
                    raise LookupError("Khong tim thay phieu ho tro.")

                if ticket["trang_thai"] == "Chuyển kiểm duyệt":
                    raise ValueError(
                        "Phieu ho tro da chuyen sang kiem duyet (MOD-06), khong the doi trang thai thu cong."
                    )

                if (
                    ticket["ma_quan_tri_vien_phu_trach"] is not None
                    and ticket["ma_quan_tri_vien_phu_trach"] != admin_id
                    and not is_super_admin
                ):
                    raise PermissionError("Phieu ho tro nay dang do nhan vien khac phu trach.")

                if new_status == "Đã đóng":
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
                            phan_loai,
                            tieu_de,
                            trang_thai,
                            ma_quan_tri_vien_phu_trach,
                            ngay_tao,
                            ngay_dong;
                        """,
                        (admin_id, ticket_id),
                    )
                else:
                    cur.execute(
                        """
                        UPDATE phieu_ho_tro
                        SET trang_thai = %s,
                            ma_quan_tri_vien_phu_trach = COALESCE(ma_quan_tri_vien_phu_trach, %s),
                            ngay_dong = NULL
                        WHERE ma_phieu = %s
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
                        (new_status, admin_id, ticket_id),
                    )
                updated_ticket = dict(cur.fetchone())

                added_message = None
                if clean_note:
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
                        (ticket_id, admin_id, clean_note),
                    )
                    added_message = dict(cur.fetchone())

            conn.commit()
            return {
                "ticket": updated_ticket,
                "reply": added_message,
            }
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def escalate_to_moderation(
        ticket_id: int,
        admin_id: int,
        is_super_admin: bool,
        sanction_log_id: int,
        appeal_content: str,
        note: str | None = None,
    ) -> dict:
        """[MOD-08][HT-02-01] 
        Chuyen phieu ho tro sang phan he kiem duyet (MOD-06):
        - Tao ban ghi trong bang khieu_nai lien ket toi ma_nhat_ky_bi_khieu_nai va ma_phieu.
        - Cap nhat phieu_ho_tro sang trang_thai = 'Chuyển kiểm duyệt', phan_loai = 'Khiếu nại chế tài'.
        - Ghi nhan thong bao chuyen tuyen vao trao_doi_phieu.
        """
        clean_appeal_content = (appeal_content or "").strip()
        if not clean_appeal_content or len(clean_appeal_content) > 2000:
            raise ValueError(
                "Noi dung chuyen khieu nai khong hop le (bat buoc, toi da 2000 ky tu)."
            )

        clean_note = (note or "").strip() if note is not None else ""
        if len(clean_note) > 1800:
            raise ValueError("Ghi chu chuyen kiem duyet toi da 1800 ky tu.")

        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        ma_phieu,
                        ma_nguoi_dung,
                        phan_loai,
                        trang_thai,
                        ma_quan_tri_vien_phu_trach
                    FROM phieu_ho_tro
                    WHERE ma_phieu = %s
                    FOR UPDATE;
                    """,
                    (ticket_id,),
                )
                ticket = cur.fetchone()
                if not ticket:
                    raise LookupError("Khong tim thay phieu ho tro.")

                if ticket["trang_thai"] == "Đã đóng":
                    raise ValueError("Phieu ho tro da dong, khong the chuyen kiem duyet.")
                if ticket["trang_thai"] == "Chuyển kiểm duyệt":
                    raise ValueError("Phieu ho tro nay da duoc chuyen kiem duyet truoc do.")

                if (
                    ticket["ma_quan_tri_vien_phu_trach"] is not None
                    and ticket["ma_quan_tri_vien_phu_trach"] != admin_id
                    and not is_super_admin
                ):
                    raise PermissionError("Phieu ho tro nay dang do nhan vien khac phu trach.")

                cur.execute(
                    """
                    SELECT ma_khieu_nai
                    FROM khieu_nai
                    WHERE ma_phieu_ho_tro_chuyen_tu = %s
                    LIMIT 1;
                    """,
                    (ticket_id,),
                )
                if cur.fetchone():
                    raise ValueError("Phieu ho tro nay da co don khieu nai lien ket.")

                cur.execute(
                    """
                    SELECT
                        ma_nhat_ky,
                        ma_tai_khoan_bi_xu_ly,
                        bien_phap
                    FROM nhat_ky_kiem_duyet
                    WHERE ma_nhat_ky = %s;
                    """,
                    (sanction_log_id,),
                )
                sanction = cur.fetchone()
                if not sanction:
                    raise LookupError("Khong tim thay ban ghi che tai can khieu nai.")
                if sanction["ma_tai_khoan_bi_xu_ly"] != ticket["ma_nguoi_dung"]:
                    raise ValueError("Ban ghi che tai nay khong thuoc ve chu phieu ho tro.")
                if sanction["bien_phap"] not in SupportTicketModel.APPEALABLE_MEASURES:
                    raise ValueError(
                        f"Ban ghi loai '{sanction['bien_phap']}' khong phai la che tai co the khieu nai."
                    )

                cur.execute(
                    """
                    INSERT INTO khieu_nai (
                        ma_nhat_ky_bi_khieu_nai,
                        ma_phieu_ho_tro_chuyen_tu,
                        noi_dung,
                        trang_thai
                    )
                    VALUES (%s, %s, %s, 'Chờ xử lý')
                    RETURNING
                        ma_khieu_nai,
                        ma_nhat_ky_bi_khieu_nai,
                        ma_phieu_ho_tro_chuyen_tu,
                        noi_dung,
                        trang_thai,
                        ngay_gui;
                    """,
                    (sanction_log_id, ticket_id, clean_appeal_content),
                )
                appeal = dict(cur.fetchone())

                cur.execute(
                    """
                    UPDATE phieu_ho_tro
                    SET trang_thai = 'Chuyển kiểm duyệt',
                        phan_loai = 'Khiếu nại chế tài',
                        ma_quan_tri_vien_phu_trach = COALESCE(ma_quan_tri_vien_phu_trach, %s)
                    WHERE ma_phieu = %s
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
                    (admin_id, ticket_id),
                )
                updated_ticket = dict(cur.fetchone())

                handoff_text = (
                    f"[Chuyen kiem duyet - Don khieu nai #{appeal['ma_khieu_nai']}] "
                    f"Phieu ho tro da duoc chuyen sang bo phan kiem duyet (MOD-06) de xem xet che tai #{sanction_log_id}."
                )
                if clean_note:
                    handoff_text += f" Ghi chu: {clean_note}"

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
                    (ticket_id, admin_id, handoff_text[:2000]),
                )
                handoff_message = dict(cur.fetchone())

            conn.commit()
            return {
                "ticket": updated_ticket,
                "appeal": appeal,
                "reply": handoff_message,
            }
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
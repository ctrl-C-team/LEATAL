from psycopg2.extras import RealDictCursor
from core.database import get_db_connection


class AppealModel:
    """[MOD-05][BV-04-01] Xu ly CSDL cho BV-04-02: Xem che tai, gui va theo doi khieu nai che tai."""

    APPEALABLE_MEASURES = (
        "Nhắc nhở",
        "Cảnh cáo",
        "Tạm khóa",
        "Đề xuất khóa vĩnh viễn",
        "Khóa vĩnh viễn",
        "Hạn chế ghép",
    )

    VALID_APPEAL_STATUSES = (
        "Chờ xử lý",
        "Đã xử lý",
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
    def get_user_sanctions(user_id: int, limit: int = 50, offset: int = 0) -> list[dict]:
        """[MOD-05][BV-04-01] Lay danh sach cac quyet dinh che tai co the khieu nai cua nguoi dung."""
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        nk.ma_nhat_ky,
                        nk.ma_bao_cao,
                        nk.bien_phap,
                        nk.ngay_het_han,
                        nk.ly_do,
                        nk.ngay_xu_ly,
                        kn.ma_khieu_nai,
                        kn.trang_thai AS trang_thai_khieu_nai,
                        kn.quyet_dinh AS quyet_dinh_khieu_nai
                    FROM nhat_ky_kiem_duyet nk
                    LEFT JOIN khieu_nai kn
                      ON kn.ma_nhat_ky_bi_khieu_nai = nk.ma_nhat_ky
                    WHERE nk.ma_tai_khoan_bi_xu_ly = %s
                      AND nk.bien_phap = ANY(%s)
                    ORDER BY nk.ngay_xu_ly DESC
                    LIMIT %s OFFSET %s;
                    """,
                    (user_id, list(AppealModel.APPEALABLE_MEASURES), limit, offset),
                )
                return [dict(row) for row in cur.fetchall()]
        finally:
            conn.close()

    @staticmethod
    def create_appeal(
        user_id: int,
        sanction_log_id: int,
        content: str,
        ticket_id: int | None = None,
        title: str | None = None,
        attachments: list[dict] | None = None,
    ) -> dict:
        """
        [MOD-05][BV-04-01] Tao khieu nai che tai:
        - Neu truyen ticket_id: dung phieu ho tro 'Khiếu nại chế tài' co san cua nguoi dung va chuyen sang 'Chuyển kiểm duyệt'.
        - Neu khong truyen ticket_id: tu dong tao phieu ho tro 'Khiếu nại chế tài' o trang thai 'Chuyển kiểm duyệt'.
        - Tep dinh kem (neu co) luu vao tep_dinh_kem voi ma_khieu_nai (ma_trao_doi = NULL).
        """
        if not user_id or not sanction_log_id:
            raise ValueError("Thieu ma nguoi dung hoac ma nhat ky che tai.")

        clean_content = (content or "").strip()
        if not clean_content or len(clean_content) > 2000:
            raise ValueError("Noi dung khieu nai khong hop le (bat buoc, toi da 2000 ky tu).")

        clean_title = (title or "").strip()
        if clean_title and len(clean_title) > 200:
            raise ValueError("Tieu de phieu khong duoc vuot qua 200 ky tu.")

        validated_files = AppealModel._validate_attachments(attachments)

        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                # 1. Kiem tra quyet dinh che tai thuoc ve nguoi dung va co the khieu nai
                cur.execute(
                    """
                    SELECT ma_nhat_ky, bien_phap, ngay_het_han, ly_do, ngay_xu_ly
                    FROM nhat_ky_kiem_duyet
                    WHERE ma_nhat_ky = %s
                      AND ma_tai_khoan_bi_xu_ly = %s;
                    """,
                    (sanction_log_id, user_id),
                )
                sanction = cur.fetchone()
                if not sanction:
                    raise LookupError("Khong tim thay ban ghi che tai thuoc ve tai khoan nay.")
                if sanction["bien_phap"] not in AppealModel.APPEALABLE_MEASURES:
                    raise ValueError(
                        f"Bien phap '{sanction['bien_phap']}' khong thuoc dien khieu nai che tai."
                    )

                # 2. Chong gui trung khieu nai cho cung 1 ban ghi che tai
                cur.execute(
                    """
                    SELECT ma_khieu_nai
                    FROM khieu_nai
                    WHERE ma_nhat_ky_bi_khieu_nai = %s
                    LIMIT 1;
                    """,
                    (sanction_log_id,),
                )
                if cur.fetchone():
                    raise ValueError("Ban da gui khieu nai cho quyet dinh che tai nay truoc do.")

                # 3. Xac dinh hoac tu dong tao phieu ho tro lien ket (1-1)
                if ticket_id is not None:
                    cur.execute(
                        """
                        SELECT ma_phieu, phan_loai, tieu_de, trang_thai
                        FROM phieu_ho_tro
                        WHERE ma_phieu = %s AND ma_nguoi_dung = %s;
                        """,
                        (ticket_id, user_id),
                    )
                    ticket = cur.fetchone()
                    if not ticket:
                        raise LookupError("Khong tim thay phieu ho tro de lien ket.")
                    if ticket["phan_loai"] != "Khiếu nại chế tài":
                        raise ValueError("Phieu ho tro lien ket phai co phan loai 'Khiếu nại chế tài'.")
                    if ticket["trang_thai"] == "Đã đóng":
                        raise ValueError("Khong the tao khieu nai tu phieu ho tro da dong.")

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
                        raise ValueError("Phieu ho tro nay da duoc lien ket voi mot khieu nai khac.")

                    cur.execute(
                        """
                        UPDATE phieu_ho_tro
                        SET trang_thai = 'Chuyển kiểm duyệt'
                        WHERE ma_phieu = %s
                        RETURNING ma_phieu, phan_loai, tieu_de, trang_thai, ngay_tao;
                        """,
                        (ticket_id,),
                    )
                    linked_ticket = dict(cur.fetchone())
                    resolved_ticket_id = ticket_id
                else:
                    auto_title = clean_title or f"Khiếu nại chế tài #{sanction_log_id} ({sanction['bien_phap']})"
                    auto_title = auto_title[:200]
                    cur.execute(
                        """
                        INSERT INTO phieu_ho_tro (ma_nguoi_dung, phan_loai, tieu_de, trang_thai)
                        VALUES (%s, 'Khiếu nại chế tài', %s, 'Chuyển kiểm duyệt')
                        RETURNING ma_phieu, phan_loai, tieu_de, trang_thai, ngay_tao;
                        """,
                        (user_id, auto_title),
                    )
                    linked_ticket = dict(cur.fetchone())
                    resolved_ticket_id = linked_ticket["ma_phieu"]

                    cur.execute(
                        """
                        INSERT INTO trao_doi_phieu (ma_phieu, ma_nguoi_dung, ma_quan_tri_vien, noi_dung)
                        VALUES (%s, %s, NULL, %s);
                        """,
                        (resolved_ticket_id, user_id, clean_content),
                    )

                # 4. Tao ban ghi khieu nai
                cur.execute(
                    """
                    INSERT INTO khieu_nai (
                        ma_nhat_ky_bi_khieu_nai,
                        ma_phieu_ho_tro_chuyen_tu,
                        noi_dung
                    )
                    VALUES (%s, %s, %s)
                    RETURNING
                        ma_khieu_nai,
                        ma_nhat_ky_bi_khieu_nai,
                        ma_phieu_ho_tro_chuyen_tu,
                        noi_dung,
                        trang_thai,
                        ma_quan_tri_vien_xu_ly,
                        quyet_dinh,
                        ly_do_quyet_dinh,
                        ngay_gui,
                        ngay_xu_ly;
                    """,
                    (sanction_log_id, resolved_ticket_id, clean_content),
                )
                appeal = dict(cur.fetchone())
                appeal_id = appeal["ma_khieu_nai"]

                # 5. Luu tep dinh kem gan voi khieu nai (ma_trao_doi = NULL)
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
                        VALUES (NULL, %s, %s, %s, %s, %s)
                        RETURNING
                            ma_tep,
                            ma_khieu_nai,
                            ten_tep,
                            duong_dan_tep,
                            loai_tep,
                            dung_luong_kb;
                        """,
                        (appeal_id, file_name, file_path, file_type, size_kb),
                    )
                    saved_attachments.append(dict(cur.fetchone()))

            conn.commit()
            return {
                "appeal": appeal,
                "ticket": linked_ticket,
                "attachments": saved_attachments,
            }
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def get_user_appeals(
        user_id: int,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict]:
        """[MOD-05][BV-04-01] Lay danh sach khieu nai che tai cua nguoi dung."""
        if status is not None and status not in AppealModel.VALID_APPEAL_STATUSES:
            raise ValueError(f"Trang thai khieu nai khong hop le: {status}")

        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                params: list = [user_id]
                where_status = ""
                if status is not None:
                    where_status = "AND kn.trang_thai = %s"
                    params.append(status)
                params.extend([limit, offset])

                cur.execute(
                    f"""
                    SELECT
                        kn.ma_khieu_nai,
                        kn.ma_nhat_ky_bi_khieu_nai,
                        nk.bien_phap,
                        nk.ngay_het_han,
                        nk.ly_do AS ly_do_che_tai,
                        kn.ma_phieu_ho_tro_chuyen_tu,
                        p.tieu_de AS tieu_de_phieu,
                        kn.noi_dung,
                        kn.trang_thai,
                        kn.quyet_dinh,
                        kn.ly_do_quyet_dinh,
                        kn.ngay_gui,
                        kn.ngay_xu_ly,
                        (
                            SELECT COUNT(*)
                            FROM tep_dinh_kem t
                            WHERE t.ma_khieu_nai = kn.ma_khieu_nai
                        ) AS so_tep_dinh_kem
                    FROM khieu_nai kn
                    JOIN nhat_ky_kiem_duyet nk
                      ON nk.ma_nhat_ky = kn.ma_nhat_ky_bi_khieu_nai
                    JOIN phieu_ho_tro p
                      ON p.ma_phieu = kn.ma_phieu_ho_tro_chuyen_tu
                    WHERE nk.ma_tai_khoan_bi_xu_ly = %s
                    {where_status}
                    ORDER BY kn.ngay_gui DESC
                    LIMIT %s OFFSET %s;
                    """,
                    tuple(params),
                )
                return [dict(row) for row in cur.fetchall()]
        finally:
            conn.close()

    @staticmethod
    def get_appeal_detail(user_id: int, appeal_id: int) -> dict | None:
        """[MOD-05][BV-04-01] Xem chi tiet 1 khieu nai che tai cua nguoi dung kem tep dinh kem."""
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        kn.ma_khieu_nai,
                        kn.ma_nhat_ky_bi_khieu_nai,
                        nk.bien_phap,
                        nk.ngay_het_han,
                        nk.ly_do AS ly_do_che_tai,
                        nk.ngay_xu_ly AS ngay_ap_dung_che_tai,
                        kn.ma_phieu_ho_tro_chuyen_tu,
                        p.tieu_de AS tieu_de_phieu,
                        p.trang_thai AS trang_thai_phieu,
                        kn.noi_dung,
                        kn.trang_thai,
                        kn.ma_quan_tri_vien_xu_ly,
                        kn.quyet_dinh,
                        kn.ly_do_quyet_dinh,
                        kn.ngay_gui,
                        kn.ngay_xu_ly
                    FROM khieu_nai kn
                    JOIN nhat_ky_kiem_duyet nk
                      ON nk.ma_nhat_ky = kn.ma_nhat_ky_bi_khieu_nai
                    JOIN phieu_ho_tro p
                      ON p.ma_phieu = kn.ma_phieu_ho_tro_chuyen_tu
                    WHERE kn.ma_khieu_nai = %s
                      AND nk.ma_tai_khoan_bi_xu_ly = %s;
                    """,
                    (appeal_id, user_id),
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
                return {"appeal": dict(appeal), "attachments": attachments}
        finally:
            conn.close()
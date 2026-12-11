import hashlib
import json
from psycopg2.extras import RealDictCursor
from core.database import get_db_connection


class ReportModel:
    """[MOD-05][BV-01-01][BV-01-02] Xu ly CSDL cho BV-01-01 (Bao cao vi pham) va BV-01-02 (Theo doi lich su bao cao)."""

    VALID_EVIDENCE_TYPES = (
        "Ảnh người dùng",
        "Trích chat hệ thống",
        "Hồ sơ chụp",
        "Siêu dữ liệu phiên",
    )

    @staticmethod
    def _compute_sha256(content: str) -> str:
        return hashlib.sha256(content.encode("utf-8")).hexdigest()

    @staticmethod
    def get_active_reasons() -> list[dict]:
        """[MOD-05][BV-01-01] Lay danh sach ly do bao cao dang hien thi."""
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT ma_ly_do, ten_ly_do, muc_do
                    FROM ly_do_bao_cao
                    WHERE trang_thai = 'Hiện'
                    ORDER BY
                        CASE muc_do
                            WHEN 'Khẩn cấp' THEN 1
                            WHEN 'Nặng' THEN 2
                            ELSE 3
                        END,
                        ma_ly_do ASC;
                    """
                )
                return [dict(row) for row in cur.fetchall()]
        finally:
            conn.close()

    @staticmethod
    def create_report(
        reporter_id: int,
        target_id: int,
        reason_code: str,
        session_id: int | None = None,
        conversation_id: int | None = None,
        login_session_id: int | None = None,
        description: str | None = None,
        evidences: list[dict] | None = None,
    ) -> dict:
        """
        [MOD-05][BV-01-01] Tao bao cao vi pham (khong ngat phien goi) va tu dong luu bang chung kem ma bam SHA-256.
        Rang buoc CSDL: chi truyen ma_phien HOAC ma_cuoc_tro_chuyen (XOR).
        """
        if not reporter_id or not target_id:
            raise ValueError("Thieu ma nguoi bao cao hoac nguoi bi bao cao.")
        if reporter_id == target_id:
            raise ValueError("Khong the tu bao cao chinh minh.")
        if (session_id is not None) == (conversation_id is not None):
            raise ValueError("Phai truyen dung 1 trong 2: ma_phien hoac ma_cuoc_tro_chuyen.")
        if description is not None and len(description) > 500:
            raise ValueError("Mo ta khong duoc vuot qua 500 ky tu.")

        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                # 1. Kiem tra ly do bao cao hop le va dang hien
                cur.execute(
                    """
                    SELECT ma_ly_do, ten_ly_do, muc_do
                    FROM ly_do_bao_cao
                    WHERE ma_ly_do = %s AND trang_thai = 'Hiện';
                    """,
                    (reason_code,),
                )
                reason = cur.fetchone()
                if not reason:
                    raise ValueError(f"Ly do bao cao khong hop le hoac da bi an: {reason_code}")

                # 2. Kiem tra nguoi bi bao cao va chup ho so hien tai
                cur.execute(
                    """
                    SELECT ma_nguoi_dung, ten_hien_thi, anh_dai_dien, ma_trinh_do
                    FROM nguoi_dung
                    WHERE ma_nguoi_dung = %s;
                    """,
                    (target_id,),
                )
                target_user = cur.fetchone()
                if not target_user:
                    raise ValueError("Nguoi dung bi bao cao khong ton tai.")

                # 3. Kiem tra ngu canh (phien luyen tap hoac cuoc tro chuyen)
                session_meta = None
                if session_id is not None:
                    cur.execute(
                        """
                        SELECT ma_phien, loai_phien, trang_thai, thoi_diem_bat_dau, thoi_diem_ket_thuc
                        FROM phien_luyen_tap
                        WHERE ma_phien = %s;
                        """,
                        (session_id,),
                    )
                    session_meta = cur.fetchone()
                    if not session_meta:
                        raise ValueError("Phien luyen tap khong ton tai.")

                    # Kiem tra rang buoc UNIQUE (ma_nguoi_bao_cao, ma_phien)
                    cur.execute(
                        """
                        SELECT ma_bao_cao
                        FROM bao_cao_vi_pham
                        WHERE ma_nguoi_bao_cao = %s AND ma_phien = %s
                        LIMIT 1;
                        """,
                        (reporter_id, session_id),
                    )
                    if cur.fetchone():
                        raise ValueError("Ban da bao cao phien luyen tap nay truoc do.")
                else:
                    cur.execute(
                        """
                        SELECT ma_cuoc_tro_chuyen
                        FROM cuoc_tro_chuyen
                        WHERE ma_cuoc_tro_chuyen = %s;
                        """,
                        (conversation_id,),
                    )
                    if not cur.fetchone():
                        raise ValueError("Cuoc tro chuyen khong ton tai.")

                # 4. Xac dinh ma_phien_dang_nhap hop le (bat buoc theo schema)
                resolved_login_id = login_session_id
                if resolved_login_id is not None:
                    cur.execute(
                        """
                        SELECT ma_phien_dang_nhap
                        FROM phien_dang_nhap
                        WHERE ma_phien_dang_nhap = %s;
                        """,
                        (resolved_login_id,),
                    )
                    if not cur.fetchone():
                        raise ValueError("Phien dang nhap (ma_phien_dang_nhap) khong ton tai.")
                else:
                    cur.execute(
                        """
                        SELECT ma_phien_dang_nhap
                        FROM phien_dang_nhap
                        WHERE ma_nguoi_dung = %s
                        ORDER BY ma_phien_dang_nhap DESC
                        LIMIT 1;
                        """,
                        (reporter_id,),
                    )
                    row_login = cur.fetchone()
                    if not row_login:
                        raise ValueError("Khong tim thay phien dang nhap hop le de gan vao bao cao.")
                    resolved_login_id = row_login["ma_phien_dang_nhap"]

                # 5. Luu bao cao vi pham (khong ngat phien goi)
                cur.execute(
                    """
                    INSERT INTO bao_cao_vi_pham (
                        ma_nguoi_bao_cao,
                        ma_nguoi_bi_bao_cao,
                        ma_ly_do,
                        ma_phien,
                        ma_cuoc_tro_chuyen,
                        ma_phien_dang_nhap,
                        mo_ta
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    RETURNING
                        ma_bao_cao,
                        ma_nguoi_bao_cao,
                        ma_nguoi_bi_bao_cao,
                        ma_ly_do,
                        ma_phien,
                        ma_cuoc_tro_chuyen,
                        ma_phien_dang_nhap,
                        mo_ta,
                        trang_thai,
                        ngay_gui;
                    """,
                    (
                        reporter_id,
                        target_id,
                        reason_code,
                        session_id,
                        conversation_id,
                        resolved_login_id,
                        description,
                    ),
                )
                report_record = dict(cur.fetchone())
                report_id = report_record["ma_bao_cao"]

                # 6. Chuan bi danh sach bang chung tu dong + nguoi dung dinh kem
                evidence_rows_to_insert = []

                # 6a. Tu dong luu ho so chup cua nguoi bi bao cao
                profile_json = json.dumps(dict(target_user), ensure_ascii=False, sort_keys=True, default=str)
                evidence_rows_to_insert.append(
                    ("Hồ sơ chụp", profile_json, None)
                )

                # 6b. Tu dong luu sieu du lieu phien neu bao cao tu phien luyen tap
                if session_meta is not None:
                    session_json = json.dumps(dict(session_meta), ensure_ascii=False, sort_keys=True, default=str)
                    evidence_rows_to_insert.append(
                        ("Siêu dữ liệu phiên", session_json, None)
                    )

                # 6c. Bang chung bo sung (anh nguoi dung, trich chat he thong...)
                for item in evidences or []:
                    ev_type = item.get("loai_bang_chung")
                    ev_content = item.get("noi_dung")
                    ev_path = item.get("duong_dan_tep")
                    if ev_type not in ReportModel.VALID_EVIDENCE_TYPES:
                        raise ValueError(f"Loai bang chung khong hop le: {ev_type}")
                    if not ev_content and not ev_path:
                        raise ValueError("Moi bang chung phai co noi_dung hoac duong_dan_tep.")
                    if ev_path is not None and len(ev_path) > 255:
                        raise ValueError("duong_dan_tep khong duoc vuot qua 255 ky tu.")
                    evidence_rows_to_insert.append((ev_type, ev_content, ev_path))

                saved_evidences = []
                for ev_type, ev_content, ev_path in evidence_rows_to_insert:
                    raw_hash_input = f"{report_id}|{ev_type}|{ev_content or ''}|{ev_path or ''}"
                    sha_hex = ReportModel._compute_sha256(raw_hash_input)
                    cur.execute(
                        """
                        INSERT INTO bang_chung (
                            ma_bao_cao,
                            loai_bang_chung,
                            noi_dung,
                            duong_dan_tep,
                            ma_bam
                        )
                        VALUES (%s, %s, %s, %s, %s)
                        RETURNING
                            ma_bang_chung,
                            ma_bao_cao,
                            loai_bang_chung,
                            noi_dung,
                            duong_dan_tep,
                            ma_bam,
                            ngay_tao;
                        """,
                        (report_id, ev_type, ev_content, ev_path, sha_hex),
                    )
                    saved_evidences.append(dict(cur.fetchone()))

            conn.commit()
            return {"report": report_record, "evidences": saved_evidences}
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def get_user_reports(reporter_id: int, limit: int = 50, offset: int = 0) -> list[dict]:
        """[MOD-05][BV-01-02] Lay lich su bao cao vi pham do nguoi dung da gui."""
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        bc.ma_bao_cao,
                        bc.ma_nguoi_bi_bao_cao,
                        nd.ten_hien_thi AS ten_nguoi_bi_bao_cao,
                        bc.ma_ly_do,
                        ld.ten_ly_do,
                        ld.muc_do,
                        bc.ma_phien,
                        bc.ma_cuoc_tro_chuyen,
                        bc.mo_ta,
                        bc.trang_thai,
                        bc.ngay_gui,
                        (
                            SELECT COUNT(*)
                            FROM bang_chung bch
                            WHERE bch.ma_bao_cao = bc.ma_bao_cao
                        ) AS so_bang_chung
                    FROM bao_cao_vi_pham bc
                    JOIN ly_do_bao_cao ld ON ld.ma_ly_do = bc.ma_ly_do
                    JOIN nguoi_dung nd ON nd.ma_nguoi_dung = bc.ma_nguoi_bi_bao_cao
                    WHERE bc.ma_nguoi_bao_cao = %s
                    ORDER BY bc.ngay_gui DESC
                    LIMIT %s OFFSET %s;
                    """,
                    (reporter_id, limit, offset),
                )
                return [dict(row) for row in cur.fetchall()]
        finally:
            conn.close()

    @staticmethod
    def get_report_detail(reporter_id: int, report_id: int) -> dict | None:
        """[MOD-05][BV-01-02] Xem chi tiet 1 bao cao do chinh nguoi dung gui kem danh sach bang chung."""
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        bc.ma_bao_cao,
                        bc.ma_nguoi_bao_cao,
                        bc.ma_nguoi_bi_bao_cao,
                        nd.ten_hien_thi AS ten_nguoi_bi_bao_cao,
                        bc.ma_ly_do,
                        ld.ten_ly_do,
                        ld.muc_do,
                        bc.ma_phien,
                        bc.ma_cuoc_tro_chuyen,
                        bc.mo_ta,
                        bc.trang_thai,
                        bc.ngay_gui
                    FROM bao_cao_vi_pham bc
                    JOIN ly_do_bao_cao ld ON ld.ma_ly_do = bc.ma_ly_do
                    JOIN nguoi_dung nd ON nd.ma_nguoi_dung = bc.ma_nguoi_bi_bao_cao
                    WHERE bc.ma_bao_cao = %s
                      AND bc.ma_nguoi_bao_cao = %s;
                    """,
                    (report_id, reporter_id),
                )
                report = cur.fetchone()
                if not report:
                    return None

                cur.execute(
                    """
                    SELECT
                        ma_bang_chung,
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
                return {"report": dict(report), "evidences": evidences}
        finally:
            conn.close()
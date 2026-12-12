from psycopg2.extras import RealDictCursor
from core.database import get_db_connection


class ModerationMonitorModel:
    """[MOD-06][KD-01-01] Giam sat tiep nhan bao cao va tu dong han che ghep tam thoi."""

    DEFAULT_WINDOW_HOURS = 24
    DEFAULT_MIN_UNIQUE_REPORTERS = 3
    DEFAULT_URGENT_MIN_REPORTERS = 2
    DEFAULT_RESTRICT_HOURS = 24

    @staticmethod
    def _get_int_param(
        cur,
        param_keys: tuple[str, ...],
        default_value: int,
        min_value: int = 1,
        max_value: int | None = None,
    ) -> int:
        """Doc tham so so nguyen tu bang tham_so (neu co), fallback ve gia tri mac dinh."""
        cur.execute(
            """
            SELECT ma_tham_so, gia_tri
            FROM tham_so
            WHERE ma_tham_so = ANY(%s)
            ORDER BY ma_tham_so ASC
            LIMIT 1;
            """,
            (list(param_keys),),
        )
        row = cur.fetchone()
        if not row:
            return default_value
        try:
            parsed = int(str(row["gia_tri"]).strip())
        except (TypeError, ValueError):
            return default_value
        if parsed < min_value:
            return default_value
        if max_value is not None and parsed > max_value:
            return max_value
        return parsed

    @staticmethod
    def _resolve_thresholds(
        cur,
        window_hours: int | None = None,
        min_unique_reporters: int | None = None,
        urgent_min_reporters: int | None = None,
        restrict_hours: int | None = None,
    ) -> dict:
        eff_window = (
            window_hours
            if window_hours is not None
            else ModerationMonitorModel._get_int_param(
                cur,
                ("CUA_SO_GIAM_SAT_BAO_CAO_GIO", "MOD_MONITOR_WINDOW_HOURS"),
                ModerationMonitorModel.DEFAULT_WINDOW_HOURS,
                min_value=1,
                max_value=720,
            )
        )
        eff_min_rep = (
            min_unique_reporters
            if min_unique_reporters is not None
            else ModerationMonitorModel._get_int_param(
                cur,
                ("NGUONG_BAO_CAO_HAN_CHE_GHEP", "MOD_AUTO_RESTRICT_THRESHOLD"),
                ModerationMonitorModel.DEFAULT_MIN_UNIQUE_REPORTERS,
                min_value=1,
                max_value=50,
            )
        )
        eff_urgent_rep = (
            urgent_min_reporters
            if urgent_min_reporters is not None
            else ModerationMonitorModel._get_int_param(
                cur,
                ("NGUONG_KHAN_CAP_HAN_CHE_GHEP", "MOD_AUTO_RESTRICT_URGENT_THRESHOLD"),
                ModerationMonitorModel.DEFAULT_URGENT_MIN_REPORTERS,
                min_value=1,
                max_value=20,
            )
        )
        eff_restrict = (
            restrict_hours
            if restrict_hours is not None
            else ModerationMonitorModel._get_int_param(
                cur,
                ("THOI_GIAN_HAN_CHE_GHEP_GIO", "MOD_AUTO_RESTRICT_HOURS"),
                ModerationMonitorModel.DEFAULT_RESTRICT_HOURS,
                min_value=1,
                max_value=720,
            )
        )
        return {
            "window_hours": eff_window,
            "min_unique_reporters": eff_min_rep,
            "urgent_min_reporters": eff_urgent_rep,
            "restrict_hours": eff_restrict,
        }

    @staticmethod
    def get_monitoring_dashboard(
        window_hours: int | None = None,
        min_unique_reporters: int | None = None,
        urgent_min_reporters: int | None = None,
        limit: int = 50,
    ) -> dict:
        """[MOD-06][KD-01-01] Bang giam sat tiep nhan bao cao, SLA 24h, tai khoan nguy co va han che ghep dang hieu luc."""
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                thresholds = ModerationMonitorModel._resolve_thresholds(
                    cur,
                    window_hours=window_hours,
                    min_unique_reporters=min_unique_reporters,
                    urgent_min_reporters=urgent_min_reporters,
                )
                eff_window = thresholds["window_hours"]
                eff_min_rep = thresholds["min_unique_reporters"]
                eff_urgent_rep = thresholds["urgent_min_reporters"]

                # 1. Tong quan tiep nhan & canh bao SLA 24h
                cur.execute(
                    """
                    SELECT
                        COUNT(*) FILTER (
                            WHERE bc.ngay_gui >= (CURRENT_TIMESTAMP - make_interval(hours => %s))
                        ) AS so_bao_cao_trong_cua_so,
                        COUNT(*) FILTER (
                            WHERE bc.ngay_gui >= (CURRENT_TIMESTAMP - make_interval(hours => %s))
                              AND ld.muc_do = 'Khẩn cấp'
                        ) AS so_bao_cao_khan_cap_trong_cua_so,
                        COUNT(*) FILTER (
                            WHERE bc.trang_thai = 'Tiếp nhận'
                        ) AS so_cho_tiep_nhan,
                        COUNT(*) FILTER (
                            WHERE bc.trang_thai = 'Đang xem xét'
                        ) AS so_dang_xem_xet,
                        COUNT(*) FILTER (
                            WHERE bc.trang_thai IN ('Tiếp nhận', 'Đang xem xét')
                              AND bc.ngay_gui < (CURRENT_TIMESTAMP - INTERVAL '24 hours')
                        ) AS so_qua_han_24h,
                        COUNT(*) FILTER (
                            WHERE bc.trang_thai IN ('Tiếp nhận', 'Đang xem xét')
                              AND bc.ngay_gui >= (CURRENT_TIMESTAMP - INTERVAL '24 hours')
                              AND bc.ngay_gui < (CURRENT_TIMESTAMP - INTERVAL '18 hours')
                        ) AS so_sap_qua_han_24h
                    FROM bao_cao_vi_pham bc
                    JOIN ly_do_bao_cao ld
                      ON ld.ma_ly_do = bc.ma_ly_do;
                    """,
                    (eff_window, eff_window),
                )
                raw_summary = dict(cur.fetchone())

                cur.execute(
                    """
                    SELECT COUNT(*) AS so_han_che_ghep_dang_hieu_luc
                    FROM nhat_ky_kiem_duyet nk
                    WHERE nk.bien_phap = 'Hạn chế ghép'
                      AND nk.ngay_het_han IS NOT NULL
                      AND nk.ngay_het_han > CURRENT_TIMESTAMP
                      AND NOT EXISTS (
                          SELECT 1
                          FROM nhat_ky_kiem_duyet lift
                          WHERE lift.ma_nhat_ky_lien_quan = nk.ma_nhat_ky
                            AND lift.bien_phap IN ('Gỡ hạn chế', 'Gỡ chế tài')
                      );
                    """
                )
                active_restrict_count = int(
                    cur.fetchone()["so_han_che_ghep_dang_hieu_luc"] or 0
                )

                summary = {
                    "so_bao_cao_trong_cua_so": int(raw_summary["so_bao_cao_trong_cua_so"] or 0),
                    "so_bao_cao_khan_cap_trong_cua_so": int(
                        raw_summary["so_bao_cao_khan_cap_trong_cua_so"] or 0
                    ),
                    "so_cho_tiep_nhan": int(raw_summary["so_cho_tiep_nhan"] or 0),
                    "so_dang_xem_xet": int(raw_summary["so_dang_xem_xet"] or 0),
                    "so_qua_han_24h": int(raw_summary["so_qua_han_24h"] or 0),
                    "so_sap_qua_han_24h": int(raw_summary["so_sap_qua_han_24h"] or 0),
                    "so_han_che_ghep_dang_hieu_luc": active_restrict_count,
                }

                # 2. Danh sach tai khoan bi bao cao trong cua so (gan co vuot nguong & dang han che)
                cur.execute(
                    """
                    SELECT
                        u.ma_nguoi_dung,
                        u.ten_hien_thi,
                        u.email,
                        u.trang_thai_tai_khoan,
                        COUNT(*) AS tong_bao_cao,
                        COUNT(DISTINCT bc.ma_nguoi_bao_cao) AS so_nguoi_bao_cao_doc_lap,
                        COUNT(DISTINCT bc.ma_nguoi_bao_cao) FILTER (
                            WHERE ld.muc_do = 'Khẩn cấp'
                        ) AS so_nguoi_bao_cao_khan_cap,
                        MAX(bc.ma_bao_cao) AS ma_bao_cao_moi_nhat,
                        MAX(bc.ngay_gui) AS ngay_bao_cao_moi_nhat,
                        (
                            COUNT(DISTINCT bc.ma_nguoi_bao_cao) >= %s
                            OR COUNT(DISTINCT bc.ma_nguoi_bao_cao) FILTER (
                                WHERE ld.muc_do = 'Khẩn cấp'
                            ) >= %s
                        ) AS vuot_nguong_han_che,
                        EXISTS (
                            SELECT 1
                            FROM nhat_ky_kiem_duyet nk
                            WHERE nk.ma_tai_khoan_bi_xu_ly = u.ma_nguoi_dung
                              AND nk.bien_phap = 'Hạn chế ghép'
                              AND nk.ngay_het_han IS NOT NULL
                              AND nk.ngay_het_han > CURRENT_TIMESTAMP
                              AND NOT EXISTS (
                                  SELECT 1
                                  FROM nhat_ky_kiem_duyet lift
                                  WHERE lift.ma_nhat_ky_lien_quan = nk.ma_nhat_ky
                                    AND lift.bien_phap IN ('Gỡ hạn chế', 'Gỡ chế tài')
                              )
                        ) AS dang_han_che_ghep
                    FROM bao_cao_vi_pham bc
                    JOIN ly_do_bao_cao ld
                      ON ld.ma_ly_do = bc.ma_ly_do
                    JOIN nguoi_dung u
                      ON u.ma_nguoi_dung = bc.ma_nguoi_bi_bao_cao
                    WHERE bc.trang_thai <> 'Bác bỏ'
                      AND bc.ngay_gui >= (CURRENT_TIMESTAMP - make_interval(hours => %s))
                    GROUP BY u.ma_nguoi_dung, u.ten_hien_thi, u.email, u.trang_thai_tai_khoan
                    ORDER BY vuot_nguong_han_che DESC, so_nguoi_bao_cao_doc_lap DESC, ngay_bao_cao_moi_nhat DESC
                    LIMIT %s;
                    """,
                    (eff_min_rep, eff_urgent_rep, eff_window, limit),
                )
                flagged_accounts = []
                for row in cur.fetchall():
                    item = dict(row)
                    item["tong_bao_cao"] = int(item["tong_bao_cao"] or 0)
                    item["so_nguoi_bao_cao_doc_lap"] = int(item["so_nguoi_bao_cao_doc_lap"] or 0)
                    item["so_nguoi_bao_cao_khan_cap"] = int(item["so_nguoi_bao_cao_khan_cap"] or 0)
                    flagged_accounts.append(item)

                return {
                    "thresholds": thresholds,
                    "summary": summary,
                    "flagged_accounts": flagged_accounts,
                }
        finally:
            conn.close()

    @staticmethod
    def list_active_restrictions(limit: int = 50, offset: int = 0) -> dict:
        """[MOD-06][KD-01-01] Tra cuu danh sach tai khoan dang bi Han che ghep con hieu luc."""
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT COUNT(*) AS total_count
                    FROM nhat_ky_kiem_duyet nk
                    WHERE nk.bien_phap = 'Hạn chế ghép'
                      AND nk.ngay_het_han IS NOT NULL
                      AND nk.ngay_het_han > CURRENT_TIMESTAMP
                      AND NOT EXISTS (
                          SELECT 1
                          FROM nhat_ky_kiem_duyet lift
                          WHERE lift.ma_nhat_ky_lien_quan = nk.ma_nhat_ky
                            AND lift.bien_phap IN ('Gỡ hạn chế', 'Gỡ chế tài')
                      );
                    """
                )
                total_count = int(cur.fetchone()["total_count"] or 0)

                cur.execute(
                    """
                    SELECT
                        nk.ma_nhat_ky,
                        nk.ma_bao_cao,
                        nk.ma_tai_khoan_bi_xu_ly,
                        u.ten_hien_thi AS ten_nguoi_dung,
                        u.email AS email_nguoi_dung,
                        u.trang_thai_tai_khoan,
                        nk.ma_nguoi_xu_ly,
                        COALESCE(qtv.ten_hien_thi, 'Hệ thống tự động') AS ten_nguoi_xu_ly,
                        (nk.ma_nguoi_xu_ly IS NULL) AS la_tu_dong,
                        nk.bien_phap,
                        nk.ly_do,
                        nk.ngay_xu_ly,
                        nk.ngay_het_han,
                        ROUND(
                            EXTRACT(EPOCH FROM (nk.ngay_het_han - CURRENT_TIMESTAMP)) / 3600.0,
                            2
                        ) AS so_gio_con_lai
                    FROM nhat_ky_kiem_duyet nk
                    JOIN nguoi_dung u
                      ON u.ma_nguoi_dung = nk.ma_tai_khoan_bi_xu_ly
                    LEFT JOIN quan_tri_vien qtv
                      ON qtv.ma_quan_tri_vien = nk.ma_nguoi_xu_ly
                    WHERE nk.bien_phap = 'Hạn chế ghép'
                      AND nk.ngay_het_han IS NOT NULL
                      AND nk.ngay_het_han > CURRENT_TIMESTAMP
                      AND NOT EXISTS (
                          SELECT 1
                          FROM nhat_ky_kiem_duyet lift
                          WHERE lift.ma_nhat_ky_lien_quan = nk.ma_nhat_ky
                            AND lift.bien_phap IN ('Gỡ hạn chế', 'Gỡ chế tài')
                      )
                    ORDER BY nk.ngay_het_han ASC, nk.ma_nhat_ky DESC
                    LIMIT %s OFFSET %s;
                    """,
                    (limit, offset),
                )
                items = []
                for row in cur.fetchall():
                    item = dict(row)
                    if item["so_gio_con_lai"] is not None:
                        item["so_gio_con_lai"] = float(item["so_gio_con_lai"])
                    items.append(item)

                return {
                    "items": items,
                    "total_count": total_count,
                    "limit": limit,
                    "offset": offset,
                }
        finally:
            conn.close()

    @staticmethod
    def evaluate_and_apply_match_restriction(
        target_user_id: int,
        trigger_report_id: int | None = None,
        window_hours: int | None = None,
        min_unique_reporters: int | None = None,
        urgent_min_reporters: int | None = None,
        restrict_hours: int | None = None,
    ) -> dict:
        """[MOD-06][KD-01-01] Danh gia 1 tai khoan va tu dong ap dung Han che ghep tam thoi neu vuot nguong."""
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                thresholds = ModerationMonitorModel._resolve_thresholds(
                    cur,
                    window_hours=window_hours,
                    min_unique_reporters=min_unique_reporters,
                    urgent_min_reporters=urgent_min_reporters,
                    restrict_hours=restrict_hours,
                )
                eff_window = thresholds["window_hours"]
                eff_min_rep = thresholds["min_unique_reporters"]
                eff_urgent_rep = thresholds["urgent_min_reporters"]
                eff_restrict = thresholds["restrict_hours"]

                cur.execute(
                    """
                    SELECT ma_nguoi_dung, ten_hien_thi, trang_thai_tai_khoan
                    FROM nguoi_dung
                    WHERE ma_nguoi_dung = %s
                    FOR UPDATE;
                    """,
                    (target_user_id,),
                )
                user = cur.fetchone()
                if not user:
                    raise LookupError("Khong tim thay tai khoan nguoi dung.")

                if user["trang_thai_tai_khoan"] in ("Tạm khóa", "Khóa vĩnh viễn"):
                    return {
                        "applied": False,
                        "reason": f"Tai khoan dang o trang thai '{user['trang_thai_tai_khoan']}'.",
                        "thresholds": thresholds,
                        "sanction_log": None,
                    }

                cur.execute(
                    """
                    SELECT ma_nhat_ky, ngay_het_han
                    FROM nhat_ky_kiem_duyet nk
                    WHERE nk.ma_tai_khoan_bi_xu_ly = %s
                      AND nk.bien_phap = 'Hạn chế ghép'
                      AND nk.ngay_het_han IS NOT NULL
                      AND nk.ngay_het_han > CURRENT_TIMESTAMP
                      AND NOT EXISTS (
                          SELECT 1
                          FROM nhat_ky_kiem_duyet lift
                          WHERE lift.ma_nhat_ky_lien_quan = nk.ma_nhat_ky
                            AND lift.bien_phap IN ('Gỡ hạn chế', 'Gỡ chế tài')
                      )
                    ORDER BY nk.ngay_het_han DESC
                    LIMIT 1;
                    """,
                    (target_user_id,),
                )
                existing = cur.fetchone()
                if existing:
                    return {
                        "applied": False,
                        "reason": "Tai khoan da co lenh Han che ghep dang hieu luc.",
                        "thresholds": thresholds,
                        "sanction_log": dict(existing),
                    }

                cur.execute(
                    """
                    SELECT
                        COUNT(*) AS tong_bao_cao,
                        COUNT(DISTINCT bc.ma_nguoi_bao_cao) AS so_nguoi_bao_cao_doc_lap,
                        COUNT(DISTINCT bc.ma_nguoi_bao_cao) FILTER (
                            WHERE ld.muc_do = 'Khẩn cấp'
                        ) AS so_nguoi_bao_cao_khan_cap,
                        MAX(bc.ma_bao_cao) AS ma_bao_cao_moi_nhat
                    FROM bao_cao_vi_pham bc
                    JOIN ly_do_bao_cao ld
                      ON ld.ma_ly_do = bc.ma_ly_do
                    WHERE bc.ma_nguoi_bi_bao_cao = %s
                      AND bc.trang_thai <> 'Bác bỏ'
                      AND bc.ngay_gui >= (CURRENT_TIMESTAMP - make_interval(hours => %s));
                    """,
                    (target_user_id, eff_window),
                )
                metrics = dict(cur.fetchone())
                unique_reporters = int(metrics["so_nguoi_bao_cao_doc_lap"] or 0)
                urgent_reporters = int(metrics["so_nguoi_bao_cao_khan_cap"] or 0)
                total_reports = int(metrics["tong_bao_cao"] or 0)

                triggered_by_total = unique_reporters >= eff_min_rep
                triggered_by_urgent = urgent_reporters >= eff_urgent_rep
                if not triggered_by_total and not triggered_by_urgent:
                    return {
                        "applied": False,
                        "reason": "Chua vuot nguong tu dong Han che ghep.",
                        "thresholds": thresholds,
                        "metrics": {
                            "tong_bao_cao": total_reports,
                            "so_nguoi_bao_cao_doc_lap": unique_reporters,
                            "so_nguoi_bao_cao_khan_cap": urgent_reporters,
                        },
                        "sanction_log": None,
                    }

                linked_report_id = trigger_report_id or metrics["ma_bao_cao_moi_nhat"]
                if triggered_by_urgent:
                    auto_reason = (
                        f"Tự động hạn chế ghép {eff_restrict} giờ do nhận {urgent_reporters} báo cáo "
                        f"mức Khẩn cấp (tổng {unique_reporters} người báo cáo độc lập) trong {eff_window} giờ."
                    )
                else:
                    auto_reason = (
                        f"Tự động hạn chế ghép {eff_restrict} giờ do nhận {unique_reporters} báo cáo "
                        f"từ các người dùng độc lập trong {eff_window} giờ."
                    )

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
                    VALUES (
                        %s,
                        %s,
                        NULL,
                        'Hạn chế ghép',
                        CURRENT_TIMESTAMP + make_interval(hours => %s),
                        %s
                    )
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
                    (linked_report_id, target_user_id, eff_restrict, auto_reason),
                )
                sanction_log = dict(cur.fetchone())
                conn.commit()

                return {
                    "applied": True,
                    "reason": auto_reason,
                    "thresholds": thresholds,
                    "metrics": {
                        "tong_bao_cao": total_reports,
                        "so_nguoi_bao_cao_doc_lap": unique_reporters,
                        "so_nguoi_bao_cao_khan_cap": urgent_reporters,
                    },
                    "sanction_log": sanction_log,
                }
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def scan_and_apply_match_restrictions(
        window_hours: int | None = None,
        min_unique_reporters: int | None = None,
        urgent_min_reporters: int | None = None,
        restrict_hours: int | None = None,
        limit: int = 100,
    ) -> dict:
        """[MOD-06][KD-01-01] Quet toan bo bao cao trong cua so va tu dong han che ghep cac tai khoan vuot nguong."""
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                thresholds = ModerationMonitorModel._resolve_thresholds(
                    cur,
                    window_hours=window_hours,
                    min_unique_reporters=min_unique_reporters,
                    urgent_min_reporters=urgent_min_reporters,
                    restrict_hours=restrict_hours,
                )
                eff_window = thresholds["window_hours"]
                eff_min_rep = thresholds["min_unique_reporters"]
                eff_urgent_rep = thresholds["urgent_min_reporters"]
                eff_restrict = thresholds["restrict_hours"]

                cur.execute(
                    """
                    SELECT
                        bc.ma_nguoi_bi_bao_cao,
                        COUNT(*) AS tong_bao_cao,
                        COUNT(DISTINCT bc.ma_nguoi_bao_cao) AS so_nguoi_bao_cao_doc_lap,
                        COUNT(DISTINCT bc.ma_nguoi_bao_cao) FILTER (
                            WHERE ld.muc_do = 'Khẩn cấp'
                        ) AS so_nguoi_bao_cao_khan_cap,
                        MAX(bc.ma_bao_cao) AS ma_bao_cao_moi_nhat
                    FROM bao_cao_vi_pham bc
                    JOIN ly_do_bao_cao ld
                      ON ld.ma_ly_do = bc.ma_ly_do
                    JOIN nguoi_dung u
                      ON u.ma_nguoi_dung = bc.ma_nguoi_bi_bao_cao
                    WHERE bc.trang_thai <> 'Bác bỏ'
                      AND bc.ngay_gui >= (CURRENT_TIMESTAMP - make_interval(hours => %s))
                      AND u.trang_thai_tai_khoan NOT IN ('Tạm khóa', 'Khóa vĩnh viễn')
                      AND NOT EXISTS (
                          SELECT 1
                          FROM nhat_ky_kiem_duyet nk
                          WHERE nk.ma_tai_khoan_bi_xu_ly = bc.ma_nguoi_bi_bao_cao
                            AND nk.bien_phap = 'Hạn chế ghép'
                            AND nk.ngay_het_han IS NOT NULL
                            AND nk.ngay_het_han > CURRENT_TIMESTAMP
                            AND NOT EXISTS (
                                SELECT 1
                                FROM nhat_ky_kiem_duyet lift
                                WHERE lift.ma_nhat_ky_lien_quan = nk.ma_nhat_ky
                                  AND lift.bien_phap IN ('Gỡ hạn chế', 'Gỡ chế tài')
                            )
                      )
                    GROUP BY bc.ma_nguoi_bi_bao_cao
                    HAVING COUNT(DISTINCT bc.ma_nguoi_bao_cao) >= %s
                        OR COUNT(DISTINCT bc.ma_nguoi_bao_cao) FILTER (
                            WHERE ld.muc_do = 'Khẩn cấp'
                        ) >= %s
                    ORDER BY so_nguoi_bao_cao_khan_cap DESC, so_nguoi_bao_cao_doc_lap DESC
                    LIMIT %s;
                    """,
                    (eff_window, eff_min_rep, eff_urgent_rep, limit),
                )
                candidates = cur.fetchall()

                applied_logs = []
                for cand in candidates:
                    unique_rep = int(cand["so_nguoi_bao_cao_doc_lap"] or 0)
                    urgent_rep = int(cand["so_nguoi_bao_cao_khan_cap"] or 0)
                    if urgent_rep >= eff_urgent_rep:
                        auto_reason = (
                            f"Tự động hạn chế ghép {eff_restrict} giờ do nhận {urgent_rep} báo cáo "
                            f"mức Khẩn cấp (tổng {unique_rep} người báo cáo độc lập) trong {eff_window} giờ."
                        )
                    else:
                        auto_reason = (
                            f"Tự động hạn chế ghép {eff_restrict} giờ do nhận {unique_rep} báo cáo "
                            f"từ các người dùng độc lập trong {eff_window} giờ."
                        )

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
                        VALUES (
                            %s,
                            %s,
                            NULL,
                            'Hạn chế ghép',
                            CURRENT_TIMESTAMP + make_interval(hours => %s),
                            %s
                        )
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
                            cand["ma_bao_cao_moi_nhat"],
                            cand["ma_nguoi_bi_bao_cao"],
                            eff_restrict,
                            auto_reason,
                        ),
                    )
                    applied_logs.append(dict(cur.fetchone()))

                conn.commit()
                return {
                    "thresholds": thresholds,
                    "total_applied": len(applied_logs),
                    "applied_logs": applied_logs,
                }
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
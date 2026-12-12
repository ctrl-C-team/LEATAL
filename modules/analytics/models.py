"""Aggregate PostgreSQL queries for modules/analytics (TKE-01-01 to TKE-04-01).

All queries return aggregated counts, sums, averages, and ratios only — never PII or private content.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .db import db_cursor


MIN_VALID_SESSION_SECONDS = 10


class AnalyticsModel:
    """Read-only analytical queries over PostgreSQL tables."""

    @staticmethod
    def get_growth_and_demographics(start_dt: datetime, end_dt: datetime) -> dict[str, Any]:
        """TKE-01-01: User growth scale and demographic distribution."""
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT
                    COUNT(*) AS total_users,
                    COUNT(*) FILTER (WHERE trang_thai_tai_khoan = 'Hoạt động') AS active_users,
                    COUNT(*) FILTER (WHERE trang_thai_tai_khoan = 'Chờ xác minh') AS pending_users,
                    COUNT(*) FILTER (WHERE trang_thai_tai_khoan = 'Chờ xóa') AS pending_delete_users,
                    COUNT(*) FILTER (WHERE trang_thai_tai_khoan = 'Đã ẩn danh') AS anonymized_users,
                    COUNT(*) FILTER (WHERE ngay_tao >= %s AND ngay_tao < %s) AS new_users_in_period
                FROM nguoi_dung;
                """,
                (start_dt, end_dt),
            )
            summary = dict(cur.fetchone())

            cur.execute(
                """
                SELECT DATE(ngay_tao) AS date, COUNT(*) AS count
                FROM nguoi_dung
                WHERE ngay_tao >= %s AND ngay_tao < %s
                GROUP BY DATE(ngay_tao)
                ORDER BY DATE(ngay_tao) ASC;
                """,
                (start_dt, end_dt),
            )
            daily_signups = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT COALESCE(gioi_tinh, 'Chưa khai báo') AS label, COUNT(*) AS count
                FROM nguoi_dung
                WHERE trang_thai_tai_khoan <> 'Đã ẩn danh'
                GROUP BY COALESCE(gioi_tinh, 'Chưa khai báo')
                ORDER BY count DESC;
                """
            )
            by_gender = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT COALESCE(td.ten_trinh_do, 'Chưa chọn') AS label, COUNT(*) AS count
                FROM nguoi_dung nd
                LEFT JOIN trinh_do td ON td.ma_trinh_do = nd.ma_trinh_do
                WHERE nd.trang_thai_tai_khoan <> 'Đã ẩn danh'
                GROUP BY td.thu_tu, COALESCE(td.ten_trinh_do, 'Chưa chọn')
                ORDER BY td.thu_tu ASC NULLS LAST;
                """
            )
            by_level = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT COALESCE(mt.ten_muc_tieu, 'Chưa chọn') AS label, COUNT(*) AS count
                FROM nguoi_dung nd
                LEFT JOIN muc_tieu mt ON mt.ma_muc_tieu = nd.ma_muc_tieu
                WHERE nd.trang_thai_tai_khoan <> 'Đã ẩn danh'
                GROUP BY COALESCE(mt.ten_muc_tieu, 'Chưa chọn')
                ORDER BY count DESC;
                """
            )
            by_goal = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT COALESCE(ma_quoc_gia, 'Khác') AS label, COUNT(*) AS count
                FROM nguoi_dung
                WHERE trang_thai_tai_khoan <> 'Đã ẩn danh'
                GROUP BY COALESCE(ma_quoc_gia, 'Khác')
                ORDER BY count DESC
                LIMIT 10;
                """
            )
            by_country = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT COALESCE(nt.ten_nhom, 'Chưa rõ') AS label, COUNT(*) AS count
                FROM nguoi_dung nd
                LEFT JOIN nhom_tuoi nt
                  ON nd.ngay_sinh IS NOT NULL
                 AND EXTRACT(YEAR FROM AGE(CURRENT_DATE, nd.ngay_sinh)) >= nt.tu_tuoi
                 AND (nt.den_tuoi IS NULL OR EXTRACT(YEAR FROM AGE(CURRENT_DATE, nd.ngay_sinh)) <= nt.den_tuoi)
                WHERE nd.trang_thai_tai_khoan <> 'Đã ẩn danh'
                GROUP BY nt.tu_tuoi, COALESCE(nt.ten_nhom, 'Chưa rõ')
                ORDER BY nt.tu_tuoi ASC NULLS LAST;
                """
            )
            by_age_group = [dict(r) for r in cur.fetchall()]

            return {
                "summary": summary,
                "daily_signups": daily_signups,
                "by_gender": by_gender,
                "by_level": by_level,
                "by_goal": by_goal,
                "by_country": by_country,
                "by_age_group": by_age_group,
            }

    @staticmethod
    def get_matching_and_duration(start_dt: datetime, end_dt: datetime) -> dict[str, Any]:
        """TKE-02-01: Matching performance & valid session duration (>= 10s, excluding missed calls)."""
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT
                    COUNT(*) AS total_sessions,
                    COUNT(*) FILTER (WHERE loai_phien = 'Ghép cặp') AS matched_sessions,
                    COUNT(*) FILTER (WHERE loai_phien = 'Gọi bạn bè') AS direct_friend_sessions,
                    COUNT(*) FILTER (WHERE thoi_diem_ket_noi IS NOT NULL) AS connected_sessions,
                    COUNT(*) FILTER (WHERE trang_thai = 'Không kết nối') AS missed_or_failed_sessions,
                    COUNT(*) FILTER (
                        WHERE trang_thai = 'Đã kết thúc'
                          AND thoi_diem_ket_noi IS NOT NULL
                          AND thoi_diem_ket_thuc IS NOT NULL
                          AND EXTRACT(EPOCH FROM (thoi_diem_ket_thuc - thoi_diem_ket_noi)) >= %s
                    ) AS valid_sessions,
                    COALESCE(
                        ROUND(
                            AVG(EXTRACT(EPOCH FROM (thoi_diem_ket_thuc - thoi_diem_ket_noi)))
                            FILTER (
                                WHERE trang_thai = 'Đã kết thúc'
                                  AND thoi_diem_ket_noi IS NOT NULL
                                  AND thoi_diem_ket_thuc IS NOT NULL
                                  AND EXTRACT(EPOCH FROM (thoi_diem_ket_thuc - thoi_diem_ket_noi)) >= %s
                            )::numeric,
                            2
                        ),
                        0
                    ) AS avg_valid_duration_seconds,
                    COALESCE(
                        ROUND(
                            SUM(EXTRACT(EPOCH FROM (thoi_diem_ket_thuc - thoi_diem_ket_noi)))
                            FILTER (
                                WHERE trang_thai = 'Đã kết thúc'
                                  AND thoi_diem_ket_noi IS NOT NULL
                                  AND thoi_diem_ket_thuc IS NOT NULL
                                  AND EXTRACT(EPOCH FROM (thoi_diem_ket_thuc - thoi_diem_ket_noi)) >= %s
                            )::numeric,
                            2
                        ),
                        0
                    ) AS total_valid_duration_seconds
                FROM phien_luyen_tap
                WHERE thoi_diem_bat_dau >= %s AND thoi_diem_bat_dau < %s;
                """,
                (
                    MIN_VALID_SESSION_SECONDS,
                    MIN_VALID_SESSION_SECONDS,
                    MIN_VALID_SESSION_SECONDS,
                    start_dt,
                    end_dt,
                ),
            )
            summary = dict(cur.fetchone())

            cur.execute(
                """
                SELECT
                    COALESCE(cd.ten_tieng_viet, 'Tự do') AS label,
                    COUNT(*) AS total,
                    COUNT(*) FILTER (
                        WHERE p.trang_thai = 'Đã kết thúc'
                          AND p.thoi_diem_ket_noi IS NOT NULL
                          AND p.thoi_diem_ket_thuc IS NOT NULL
                          AND EXTRACT(EPOCH FROM (p.thoi_diem_ket_thuc - p.thoi_diem_ket_noi)) >= %s
                    ) AS valid_count
                FROM phien_luyen_tap p
                LEFT JOIN chu_de cd ON cd.ma_chu_de = p.ma_chu_de
                WHERE p.thoi_diem_bat_dau >= %s AND p.thoi_diem_bat_dau < %s
                GROUP BY COALESCE(cd.ten_tieng_viet, 'Tự do')
                ORDER BY total DESC;
                """,
                (MIN_VALID_SESSION_SECONDS, start_dt, end_dt),
            )
            by_topic = [dict(r) for r in cur.fetchall()]

            return {
                "min_valid_seconds": MIN_VALID_SESSION_SECONDS,
                "summary": summary,
                "by_topic": by_topic,
            }

    @staticmethod
    def get_call_behavior_and_features(start_dt: datetime, end_dt: datetime) -> dict[str, Any]:
        """TKE-02-02: In-call behaviors (Next, End, Disconnect) & feature usage."""
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT COALESCE(ly_do_ket_thuc, 'Chưa kết thúc') AS label, COUNT(*) AS count
                FROM phien_luyen_tap
                WHERE thoi_diem_bat_dau >= %s AND thoi_diem_bat_dau < %s
                GROUP BY COALESCE(ly_do_ket_thuc, 'Chưa kết thúc')
                ORDER BY count DESC;
                """,
                (start_dt, end_dt),
            )
            end_reasons = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT loai_su_kien AS feature, COUNT(*) AS usage_count,
                       COUNT(DISTINCT ma_nguoi_dung) AS unique_users
                FROM su_kien_thong_ke
                WHERE thoi_diem >= %s AND thoi_diem < %s
                  AND loai_su_kien LIKE 'FEATURE_%%'
                GROUP BY loai_su_kien
                ORDER BY usage_count DESC;
                """,
                (start_dt, end_dt),
            )
            feature_usage = [dict(r) for r in cur.fetchall()]

            return {
                "end_reasons": end_reasons,
                "feature_usage": feature_usage,
            }

    @staticmethod
    def get_churn_and_dormant(
        prev_start: datetime,
        start_dt: datetime,
        end_dt: datetime,
        dormant_cutoff: datetime,
    ) -> dict[str, Any]:
        """TKE-03-01: Period churn rate and long-dormant active accounts."""
        with db_cursor() as cur:
            cur.execute(
                """
                WITH prev_active AS (
                    SELECT DISTINCT ma_nguoi_dung FROM tham_gia WHERE thoi_diem_vao >= %s AND thoi_diem_vao < %s
                    UNION
                    SELECT DISTINCT ma_nguoi_dung FROM phien_dang_nhap WHERE ngay_tao >= %s AND ngay_tao < %s
                ),
                curr_active AS (
                    SELECT DISTINCT ma_nguoi_dung FROM tham_gia WHERE thoi_diem_vao >= %s AND thoi_diem_vao < %s
                    UNION
                    SELECT DISTINCT ma_nguoi_dung FROM phien_dang_nhap WHERE ngay_tao >= %s AND ngay_tao < %s
                )
                SELECT
                    (SELECT COUNT(*) FROM prev_active) AS prev_active_users,
                    (SELECT COUNT(*) FROM curr_active) AS curr_active_users,
                    (SELECT COUNT(*) FROM prev_active WHERE ma_nguoi_dung NOT IN (SELECT ma_nguoi_dung FROM curr_active)) AS churned_users;
                """,
                (prev_start, start_dt, prev_start, start_dt, start_dt, end_dt, start_dt, end_dt),
            )
            churn_row = dict(cur.fetchone())

            cur.execute(
                """
                SELECT COUNT(*) AS dormant_users
                FROM nguoi_dung nd
                WHERE nd.trang_thai_tai_khoan = 'Hoạt động'
                  AND nd.ngay_tao < %s
                  AND NOT EXISTS (
                      SELECT 1 FROM phien_dang_nhap pd
                      WHERE pd.ma_nguoi_dung = nd.ma_nguoi_dung AND pd.ngay_tao >= %s
                  )
                  AND NOT EXISTS (
                      SELECT 1 FROM tham_gia tg
                      WHERE tg.ma_nguoi_dung = nd.ma_nguoi_dung AND tg.thoi_diem_vao >= %s
                  );
                """,
                (dormant_cutoff, dormant_cutoff, dormant_cutoff),
            )
            dormant_row = dict(cur.fetchone())

            return {
                **churn_row,
                "dormant_users": dormant_row["dormant_users"],
            }

    @staticmethod
    def get_deletion_funnel(start_dt: datetime, end_dt: datetime) -> dict[str, Any]:
        """TKE-04-01: Account deletion requests, reasons, 90-day recovery & permanent deletion."""
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT
                    COUNT(*) FILTER (WHERE ngay_yeu_cau_xoa IS NOT NULL AND ngay_yeu_cau_xoa >= %s AND ngay_yeu_cau_xoa < %s) AS requested_in_period,
                    COUNT(*) FILTER (WHERE trang_thai_tai_khoan = 'Chờ xóa') AS currently_pending_delete,
                    COUNT(*) FILTER (WHERE trang_thai_tai_khoan = 'Đã ẩn danh') AS permanently_deleted
                FROM nguoi_dung;
                """,
                (start_dt, end_dt),
            )
            status_row = dict(cur.fetchone())

            cur.execute(
                """
                SELECT
                    COUNT(*) FILTER (WHERE loai_su_kien = 'ACCOUNT_DELETE_REQUEST') AS event_requests,
                    COUNT(*) FILTER (WHERE loai_su_kien = 'ACCOUNT_DELETE_CANCELLED') AS recovered_within_90d
                FROM su_kien_thong_ke
                WHERE thoi_diem >= %s AND thoi_diem < %s;
                """,
                (start_dt, end_dt),
            )
            event_row = dict(cur.fetchone())

            cur.execute(
                """
                SELECT COALESCE(phan_nhom, 'Không nêu lý do') AS reason, COUNT(*) AS count
                FROM su_kien_thong_ke
                WHERE loai_su_kien = 'ACCOUNT_DELETE_REQUEST'
                  AND thoi_diem >= %s AND thoi_diem < %s
                GROUP BY COALESCE(phan_nhom, 'Không nêu lý do')
                ORDER BY count DESC;
                """,
                (start_dt, end_dt),
            )
            by_reason = [dict(r) for r in cur.fetchall()]

            return {
                **status_row,
                **event_row,
                "by_reason": by_reason,
            }

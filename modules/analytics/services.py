"""Aggregation & ratio calculation services for modules/analytics (TKE-01-01 to TKE-04-01)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Optional

from .models import AnalyticsModel


def parse_date_window(
    start_str: Optional[str] = None,
    end_str: Optional[str] = None,
    default_days: int = 30,
) -> tuple[datetime, datetime]:
    """Parse optional YYYY-MM-DD query parameters into [start_dt, end_dt) window."""
    now = datetime.now()
    if end_str:
        end_dt = datetime.strptime(end_str, "%Y-%m-%d") + timedelta(days=1)
    else:
        end_dt = now + timedelta(seconds=1)

    if start_str:
        start_dt = datetime.strptime(start_str, "%Y-%m-%d")
    else:
        start_dt = end_dt - timedelta(days=default_days)

    if start_dt >= end_dt:
        raise ValueError("Ngày bắt đầu phải nhỏ hơn hoặc bằng ngày kết thúc.")
    return start_dt, end_dt


def _safe_pct(numerator: float, denominator: float) -> float:
    if not denominator:
        return 0.0
    return round((float(numerator) / float(denominator)) * 100.0, 2)


class AnalyticsService:
    """Computes derived KPIs and ratios on top of AnalyticsModel aggregates."""

    @staticmethod
    def get_growth(start_dt: datetime, end_dt: datetime) -> dict[str, Any]:
        return AnalyticsModel.get_growth_and_demographics(start_dt, end_dt)

    @staticmethod
    def get_matching(start_dt: datetime, end_dt: datetime) -> dict[str, Any]:
        data = AnalyticsModel.get_matching_and_duration(start_dt, end_dt)
        s = data["summary"]
        total = s.get("total_sessions") or 0
        connected = s.get("connected_sessions") or 0
        valid = s.get("valid_sessions") or 0
        s["connection_rate_pct"] = _safe_pct(connected, total)
        s["valid_session_rate_pct"] = _safe_pct(valid, connected)
        return data

    @staticmethod
    def get_behavior(start_dt: datetime, end_dt: datetime) -> dict[str, Any]:
        data = AnalyticsModel.get_call_behavior_and_features(start_dt, end_dt)
        total_ends = sum(r["count"] for r in data["end_reasons"])
        for row in data["end_reasons"]:
            row["rate_pct"] = _safe_pct(row["count"], total_ends)
        return data

    @staticmethod
    def get_churn(start_dt: datetime, end_dt: datetime, dormant_days: int = 30) -> dict[str, Any]:
        span = end_dt - start_dt
        prev_start = start_dt - span
        dormant_cutoff = end_dt - timedelta(days=max(1, dormant_days))
        raw = AnalyticsModel.get_churn_and_dormant(prev_start, start_dt, end_dt, dormant_cutoff)
        prev_active = raw.get("prev_active_users") or 0
        churned = raw.get("churned_users") or 0
        raw["churn_rate_pct"] = _safe_pct(churned, prev_active)
        raw["retention_rate_pct"] = round(100.0 - raw["churn_rate_pct"], 2) if prev_active else 0.0
        raw["dormant_days"] = dormant_days
        return raw

    @staticmethod
    def get_deletion(start_dt: datetime, end_dt: datetime) -> dict[str, Any]:
        raw = AnalyticsModel.get_deletion_funnel(start_dt, end_dt)
        total_req = max(raw.get("requested_in_period") or 0, raw.get("event_requests") or 0)
        recovered = raw.get("recovered_within_90d") or 0
        raw["total_requests"] = total_req
        raw["recovery_rate_pct"] = _safe_pct(recovered, total_req)
        return raw

    @staticmethod
    def get_full_overview(
        start_dt: datetime,
        end_dt: datetime,
        dormant_days: int = 30,
    ) -> dict[str, Any]:
        return {
            "period": {
                "start": start_dt.strftime("%Y-%m-%d"),
                "end": (end_dt - timedelta(days=1)).strftime("%Y-%m-%d"),
            },
            "growth": AnalyticsService.get_growth(start_dt, end_dt),
            "matching": AnalyticsService.get_matching(start_dt, end_dt),
            "behavior": AnalyticsService.get_behavior(start_dt, end_dt),
            "churn": AnalyticsService.get_churn(start_dt, end_dt, dormant_days=dormant_days),
            "deletion": AnalyticsService.get_deletion(start_dt, end_dt),
        }

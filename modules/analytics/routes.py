"""Flask routes & REST APIs for modules/analytics (TKE-01-01 to TKE-04-01)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from functools import wraps
from typing import Any, Callable

from flask import (
    Blueprint,
    current_app,
    jsonify,
    render_template,
    request,
    session,
)

from .services import AnalyticsService, parse_date_window


analytics_bp = Blueprint(
    "analytics",
    __name__,
    url_prefix="/analytics",
    template_folder="templates",
    static_folder="static",
)


def _is_analyst_or_super_admin() -> bool:
    """Allow Analyst (MOD-07), Super Admin, or local ANALYTICS_DEV_MODE."""
    if current_app.config.get("ANALYTICS_DEV_MODE"):
        return True
    if session.get("is_super_admin") or session.get("la_super_admin"):
        return True
    modules = session.get("admin_modules") or []
    return "MOD-07" in modules


def _analyst_required(fn: Callable) -> Callable:
    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any):
        if not _is_analyst_or_super_admin():
            if request.path.startswith("/analytics/api/"):
                return jsonify({"ok": False, "error": "Bạn không có quyền truy cập phân hệ Thống kê (MOD-07)."}), 403
            return "Không có quyền truy cập phân hệ Thống kê (MOD-07).", 403
        return fn(*args, **kwargs)

    return wrapper


def _make_json_safe(obj: Any) -> Any:
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, dict):
        return {k: _make_json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_make_json_safe(v) for v in obj]
    return obj


def _window_from_request():
    start_str = request.args.get("start") or None
    end_str = request.args.get("end") or None
    dormant_days = int(request.args.get("dormant_days", "30"))
    start_dt, end_dt = parse_date_window(start_str=start_str, end_str=end_str, default_days=30)
    return start_dt, end_dt, dormant_days


@analytics_bp.route("/")
@_analyst_required
def dashboard_page():
    return render_template(
        "analytics/dashboard.html",
        dev_mode=bool(current_app.config.get("ANALYTICS_DEV_MODE")),
    )


@analytics_bp.route("/api/overview", methods=["GET"])
@_analyst_required
def api_overview():
    try:
        start_dt, end_dt, dormant_days = _window_from_request()
        data = AnalyticsService.get_full_overview(start_dt, end_dt, dormant_days=dormant_days)
        return jsonify(_make_json_safe({"ok": True, "data": data}))
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@analytics_bp.route("/api/growth", methods=["GET"])
@_analyst_required
def api_growth():
    try:
        start_dt, end_dt, _ = _window_from_request()
        return jsonify(_make_json_safe({"ok": True, "data": AnalyticsService.get_growth(start_dt, end_dt)}))
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@analytics_bp.route("/api/matching", methods=["GET"])
@_analyst_required
def api_matching():
    try:
        start_dt, end_dt, _ = _window_from_request()
        return jsonify(_make_json_safe({"ok": True, "data": AnalyticsService.get_matching(start_dt, end_dt)}))
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@analytics_bp.route("/api/behavior", methods=["GET"])
@_analyst_required
def api_behavior():
    try:
        start_dt, end_dt, _ = _window_from_request()
        return jsonify(_make_json_safe({"ok": True, "data": AnalyticsService.get_behavior(start_dt, end_dt)}))
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@analytics_bp.route("/api/churn", methods=["GET"])
@_analyst_required
def api_churn():
    try:
        start_dt, end_dt, dormant_days = _window_from_request()
        return jsonify(
            _make_json_safe(
                {"ok": True, "data": AnalyticsService.get_churn(start_dt, end_dt, dormant_days=dormant_days)}
            )
        )
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@analytics_bp.route("/api/deletion", methods=["GET"])
@_analyst_required
def api_deletion():
    try:
        start_dt, end_dt, _ = _window_from_request()
        return jsonify(_make_json_safe({"ok": True, "data": AnalyticsService.get_deletion(start_dt, end_dt)}))
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400

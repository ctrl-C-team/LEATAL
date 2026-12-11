from modules.moderation import moderation_bp
from modules.moderation.controllers.monitor import ModerationMonitorController


@moderation_bp.route("/api/monitor/dashboard", methods=["GET"])
def api_get_moderation_monitor_dashboard():
    """[MOD-06][KD-01-01] Bang giam sat tiep nhan bao cao, canh bao SLA 24h va tai khoan nguy co."""
    return ModerationMonitorController.get_monitoring_dashboard()


@moderation_bp.route("/api/monitor/restrictions", methods=["GET"])
def api_list_active_match_restrictions():
    """[MOD-06][KD-01-01] Tra cuu danh sach tai khoan dang bi Han che ghep con hieu luc."""
    return ModerationMonitorController.list_active_restrictions()


@moderation_bp.route("/api/monitor/users/<int:user_id>/evaluate", methods=["POST"])
def api_evaluate_user_match_restriction(user_id: int):
    """[MOD-06][KD-01-01] Danh gia 1 tai khoan va tu dong ap dung Han che ghep tam thoi neu vuot nguong."""
    return ModerationMonitorController.evaluate_user_restriction(user_id)


@moderation_bp.route("/api/monitor/scan", methods=["POST"])
def api_scan_and_apply_match_restrictions():
    """[MOD-06][KD-01-01] Quet bao cao trong cua so thoi gian va tu dong han che ghep cac tai khoan vuot nguong."""
    return ModerationMonitorController.scan_and_apply_restrictions()
from modules.moderation import moderation_bp
from modules.moderation.controllers.statistics import ModerationStatisticsController


@moderation_bp.route("/api/statistics", methods=["GET"])
def api_get_moderation_statistics():
    """[MOD-06][KD-07-01] Thong ke tong quan kiem duyet (bao cao, ty le xu ly tu dong, tai pham, khieu nai)."""
    return ModerationStatisticsController.get_overview_statistics()


@moderation_bp.route("/api/statistics/repeat-offenders", methods=["GET"])
def api_get_repeat_offenders():
    """[MOD-06][KD-07-01] Tra cuu danh sach tai khoan tai pham co loc theo thoi gian va so lan che tai."""
    return ModerationStatisticsController.get_repeat_offenders()
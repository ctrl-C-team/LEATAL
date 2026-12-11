from modules.support_desk import support_desk_bp
from modules.support_desk.controllers.statistics import SupportStatisticsController


@support_desk_bp.route("/api/statistics", methods=["GET"])
def api_get_support_statistics():
    """[MOD-08][HT-03-01] Thong ke tong quan xu ly phieu ho tro (theo trang thai, phan loai, nhan vien, theo ngay)."""
    return SupportStatisticsController.get_overview_statistics()


@support_desk_bp.route("/api/statistics/history", methods=["GET"])
def api_get_support_ticket_history():
    """[MOD-08][HT-03-01] Tra cuu lich su xu ly phieu ho tro co bo loc va phan trang."""
    return SupportStatisticsController.get_ticket_history()
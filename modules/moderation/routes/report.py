from modules.moderation import moderation_bp
from modules.moderation.controllers.report import ModerationReportController


@moderation_bp.route("/api/reports", methods=["GET"])
def api_get_report_queue():
    """[MOD-06][KD-02-01] Lay hang doi bao cao vi pham (uu tien muc do Khan cap -> Nang -> Nhe)."""
    return ModerationReportController.get_report_queue()


@moderation_bp.route("/api/reports/<int:report_id>", methods=["GET"])
def api_get_report_detail(report_id: int):
    """[MOD-06][KD-03-01] Xem chi tiet bao cao vi pham kem bang chung va lich su che tai."""
    return ModerationReportController.get_report_detail(report_id)


@moderation_bp.route("/api/reports/<int:report_id>/claim", methods=["POST"])
def api_claim_report(report_id: int):
    """[MOD-06][KD-02-01] Kiem duyet vien nhan xu ly bao cao ('Tiếp nhận' -> 'Đang xem xét')."""
    return ModerationReportController.claim_report(report_id)


@moderation_bp.route("/api/reports/<int:report_id>/resolve", methods=["POST"])
def api_resolve_report(report_id: int):
    """[MOD-06][KD-04-01] Ra quyet dinh xu ly bao cao, ghi nhat ky kiem duyet va thu hoi phien neu khoa."""
    return ModerationReportController.resolve_report(report_id)
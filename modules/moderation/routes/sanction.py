from modules.moderation import moderation_bp
from modules.moderation.controllers.sanction import ModerationSanctionController


@moderation_bp.route("/api/sanctions", methods=["GET"])
def api_get_sanction_logs():
    """[MOD-06][KD-06-01] Tra cuu nhat ky che tai, loc che tai dang hieu luc hoac de xuat khoa vinh vien."""
    return ModerationSanctionController.get_sanction_logs()


@moderation_bp.route("/api/sanctions", methods=["POST"])
def api_create_manual_sanction():
    """[MOD-06][KD-04-01] Ap dung che tai chu dong cho tai khoan vi pham."""
    return ModerationSanctionController.create_manual_sanction()


@moderation_bp.route("/api/sanctions/<int:log_id>", methods=["GET"])
def api_get_sanction_detail(log_id: int):
    """[MOD-06][KD-06-01] Xem chi tiet 1 ban ghi che tai kem ban ghi cha va cac xu ly lien quan."""
    return ModerationSanctionController.get_sanction_detail(log_id)


@moderation_bp.route("/api/sanctions/<int:proposal_log_id>/review", methods=["POST"])
def api_review_permanent_ban_proposal(proposal_log_id: int):
    """[MOD-06][KD-04-01] Super Admin phe duyet hoac tu choi 'Đề xuất khóa vĩnh viễn'."""
    return ModerationSanctionController.review_permanent_ban_proposal(proposal_log_id)


@moderation_bp.route("/api/sanctions/<int:log_id>/lift", methods=["POST"])
def api_lift_sanction(log_id: int):
    """[MOD-06][KD-04-02] Chu dong mo khoa, go han che hoac go che tai."""
    return ModerationSanctionController.lift_sanction(log_id)
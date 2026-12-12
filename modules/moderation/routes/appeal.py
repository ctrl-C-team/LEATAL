from modules.moderation import moderation_bp
from modules.moderation.controllers.appeal import ModerationAppealController


@moderation_bp.route("/api/appeals", methods=["GET"])
def api_get_appeal_queue():
    """[MOD-06][KD-05-01] Lay hang doi khieu nai che tai (uu tien don Cho xu ly va che tai nang)."""
    return ModerationAppealController.get_appeal_queue()


@moderation_bp.route("/api/appeals/<int:appeal_id>", methods=["GET"])
def api_get_appeal_detail(appeal_id: int):
    """[MOD-06][KD-05-01] Xem chi tiet don khieu nai kem tep dinh kem, che tai goc va lich su trao doi phieu."""
    return ModerationAppealController.get_appeal_detail(appeal_id)


@moderation_bp.route("/api/appeals/<int:appeal_id>/resolve", methods=["POST"])
def api_resolve_appeal(appeal_id: int):
    """[MOD-06][KD-05-01] Ra quyet dinh giai quyet khieu nai (Giu nguyen / Giam nhe / Go phat)."""
    return ModerationAppealController.resolve_appeal(appeal_id)
from modules.safety_support import safety_support_bp
from modules.safety_support.controllers.appeal import AppealController


@safety_support_bp.route("/api/sanctions", methods=["GET"])
def api_get_user_sanctions():
    """[MOD-05][BV-04-01] Lay danh sach quyet dinh che tai co the khieu nai cua nguoi dung."""
    return AppealController.get_user_sanctions()


@safety_support_bp.route("/api/appeals", methods=["POST"])
def api_create_appeal():
    """[MOD-05][BV-04-01] Gui khieu nai che tai kem tep dinh kem va lien ket phieu ho tro."""
    return AppealController.create_appeal()


@safety_support_bp.route("/api/appeals", methods=["GET"])
def api_get_user_appeals():
    """[MOD-05][BV-04-01] Lay danh sach khieu nai che tai cua nguoi dung."""
    return AppealController.get_user_appeals()


@safety_support_bp.route("/api/appeals/<int:appeal_id>", methods=["GET"])
def api_get_appeal_detail(appeal_id: int):
    """[MOD-05][BV-04-01] Xem chi tiet 1 khieu nai che tai kem tep dinh kem."""
    return AppealController.get_appeal_detail(appeal_id)
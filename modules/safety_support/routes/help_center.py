from modules.safety_support import safety_support_bp
from modules.safety_support.controllers.help_center import HelpCenterController


@safety_support_bp.route("/api/help-center/categories", methods=["GET"])
def api_get_help_categories():
    """[MOD-05][BV-05-01] Lay danh sach danh muc huong dan (FAQ)."""
    return HelpCenterController.get_categories()


@safety_support_bp.route("/api/help-center/guides", methods=["GET"])
def api_get_help_guides():
    """[MOD-05][BV-05-01] Lay danh sach bai huong dan dang hien thi (ho tro loc theo danh muc, tu khoa)."""
    return HelpCenterController.get_guides()


@safety_support_bp.route("/api/help-center/guides/<int:guide_id>", methods=["GET"])
def api_get_help_guide_detail(guide_id: int):
    """[MOD-05][BV-05-01] Xem chi tiet 1 bai huong dan."""
    return HelpCenterController.get_guide_detail(guide_id)


@safety_support_bp.route("/api/help-center/policies", methods=["GET"])
def api_get_active_policies():
    """[MOD-05][BV-05-01] Lay danh sach dieu khoan, quyen rieng tu, quy tac cong dong dang co hieu luc."""
    return HelpCenterController.get_policies()


@safety_support_bp.route("/api/help-center/policies/<int:policy_id>", methods=["GET"])
def api_get_policy_detail(policy_id: int):
    """[MOD-05][BV-05-01] Xem chi tiet 1 van ban chinh sach dang co hieu luc."""
    return HelpCenterController.get_policy_detail(policy_id)
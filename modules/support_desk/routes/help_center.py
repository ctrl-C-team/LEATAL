from modules.support_desk import support_desk_bp
from modules.support_desk.controllers.help_center import SupportHelpCenterController


# =========================================================================
# DANH MUC HUONG DAN (danh_muc_huong_dan)
# =========================================================================

@support_desk_bp.route("/api/help-center/categories", methods=["GET"])
def api_get_help_categories():
    """[MOD-08][HT-04-01] Lay danh sach danh muc huong dan kem thong ke so bai viet."""
    return SupportHelpCenterController.get_categories()


@support_desk_bp.route("/api/help-center/categories", methods=["POST"])
def api_create_help_category():
    """[MOD-08][HT-04-01] Tao moi danh muc huong dan."""
    return SupportHelpCenterController.create_category()


@support_desk_bp.route("/api/help-center/categories/<string:category_code>", methods=["PATCH", "PUT"])
def api_update_help_category(category_code: str):
    """[MOD-08][HT-04-01] Cap nhat ten hoac thu tu danh muc huong dan."""
    return SupportHelpCenterController.update_category(category_code)


@support_desk_bp.route("/api/help-center/categories/<string:category_code>", methods=["DELETE"])
def api_delete_help_category(category_code: str):
    """[MOD-08][HT-04-01] Xoa danh muc huong dan (khi khong con bai viet nao thuoc danh muc)."""
    return SupportHelpCenterController.delete_category(category_code)


# =========================================================================
# BAI VIET HUONG DAN / FAQ (huong_dan)
# =========================================================================

@support_desk_bp.route("/api/help-center/articles", methods=["GET"])
def api_get_help_articles():
    """[MOD-08][HT-04-01] Lay danh sach bai viet huong dan (bao gom ca An va Hien)."""
    return SupportHelpCenterController.get_articles()


@support_desk_bp.route("/api/help-center/articles", methods=["POST"])
def api_create_help_article():
    """[MOD-08][HT-04-01] Tao moi bai viet huong dan / FAQ."""
    return SupportHelpCenterController.create_article()


@support_desk_bp.route("/api/help-center/articles/<int:article_id>", methods=["GET"])
def api_get_help_article_detail(article_id: int):
    """[MOD-08][HT-04-01] Xem chi tiet mot bai viet huong dan."""
    return SupportHelpCenterController.get_article_detail(article_id)


@support_desk_bp.route("/api/help-center/articles/<int:article_id>", methods=["PATCH", "PUT"])
def api_update_help_article(article_id: int):
    """[MOD-08][HT-04-01] Cap nhat noi dung, thu tu, danh muc hoac trang thai An/Hien cua bai viet."""
    return SupportHelpCenterController.update_article(article_id)


@support_desk_bp.route("/api/help-center/articles/<int:article_id>", methods=["DELETE"])
def api_delete_help_article(article_id: int):
    """[MOD-08][HT-04-01] Xoa bai viet huong dan."""
    return SupportHelpCenterController.delete_article(article_id)
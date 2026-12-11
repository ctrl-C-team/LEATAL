from modules.safety_support import safety_support_bp
from modules.safety_support.controllers.block import BlockController


@safety_support_bp.route("/api/blocks", methods=["GET"])
def api_get_blocked_users():
    """[MOD-05][BV-02-01] Lay danh sach nguoi dung dang bi chan."""
    return BlockController.get_blocked_users()


@safety_support_bp.route("/api/blocks", methods=["POST"])
def api_block_user():
    """[MOD-05][BV-02-01] Chan nguoi dung (ngat phien goi ngay & bao auto_next neu dang goi ghep)."""
    return BlockController.block_user()


@safety_support_bp.route("/api/blocks/<int:target_id>", methods=["DELETE"])
def api_unblock_user(target_id: int):
    """[MOD-05][BV-02-01] Bo chan nguoi dung."""
    return BlockController.unblock_user(target_id)
from flask import Blueprint, current_app, jsonify, request, session
from modules.safety_support.models import BlockModel

safety_support_bp = Blueprint("safety_support", __name__, url_prefix="/safety")


def _get_current_user_id() -> int | None:
    """
    Lay ma nguoi dung dang dang nhap tu Flask session.
    Ho tro header X-User-Id khi chay debug local de test doc lap truoc khi gop phan dang nhap.
    """
    uid = session.get("ma_nguoi_dung") or session.get("user_id")
    if uid is None and current_app.debug:
        uid = request.headers.get("X-User-Id")
    try:
        return int(uid) if uid is not None else None
    except (TypeError, ValueError):
        return None


@safety_support_bp.route("/api/blocks", methods=["GET"])
def api_get_blocked_users():
    """BV-02-01: Lay danh sach nguoi dung dang bi chan."""
    user_id = _get_current_user_id()
    if not user_id:
        return jsonify({"error": "Vui long dang nhap."}), 401

    blocked_list = BlockModel.get_blocked_users(user_id)
    return jsonify({"blocked_users": blocked_list, "total": len(blocked_list)}), 200


@safety_support_bp.route("/api/blocks", methods=["POST"])
def api_block_user():
    """BV-02-01: Chan nguoi dung (ngat phien goi ngay & bao auto_next neu dang goi ghep)."""
    user_id = _get_current_user_id()
    if not user_id:
        return jsonify({"error": "Vui long dang nhap."}), 401

    data = request.get_json(silent=True) or {}
    try:
        target_id = int(data.get("target_user_id"))
    except (TypeError, ValueError):
        return jsonify({"error": "target_user_id khong hop le."}), 400

    session_id = data.get("session_id")
    if session_id is not None:
        try:
            session_id = int(session_id)
        except (TypeError, ValueError):
            return jsonify({"error": "session_id khong hop le."}), 400

    try:
        result = BlockModel.block_user(
            blocker_id=user_id,
            target_id=target_id,
            active_session_id=session_id,
        )
        return jsonify({"message": "Da chan nguoi dung.", **result}), 200
    except ValueError as e:
        return jsonify({"error": str(e)}), 400


@safety_support_bp.route("/api/blocks/<int:target_id>", methods=["DELETE"])
def api_unblock_user(target_id: int):
    """BV-02-01: Bo chan nguoi dung."""
    user_id = _get_current_user_id()
    if not user_id:
        return jsonify({"error": "Vui long dang nhap."}), 401

    unblocked = BlockModel.unblock_user(blocker_id=user_id, target_id=target_id)
    if not unblocked:
        return jsonify({"error": "Nguoi dung nay khong nam trong danh sach chan."}), 404

    return jsonify({"message": "Da bo chan nguoi dung.", "target_user_id": target_id}), 200
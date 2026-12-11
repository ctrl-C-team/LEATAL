from flask import jsonify, request
from modules.safety_support import get_current_user_id
from modules.safety_support.models.block import BlockModel


class BlockController:
    """[MOD-05][BV-02-01] Xu ly nghiep vu cho BV-02-01: Chan nguoi dung & Quan ly bo chan."""

    @staticmethod
    def get_blocked_users():
        """[MOD-05][BV-02-01] get_blocked_users."""
        user_id = get_current_user_id()
        if not user_id:
            return jsonify({"error": "Vui long dang nhap."}), 401

        blocked_list = BlockModel.get_blocked_users(user_id)
        return jsonify({"blocked_users": blocked_list, "total": len(blocked_list)}), 200

    @staticmethod
    def block_user():
        """[MOD-05][BV-02-01] block_user."""
        user_id = get_current_user_id()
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

    @staticmethod
    def unblock_user(target_id: int):
        """[MOD-05][BV-02-01] unblock_user."""
        user_id = get_current_user_id()
        if not user_id:
            return jsonify({"error": "Vui long dang nhap."}), 401

        unblocked = BlockModel.unblock_user(blocker_id=user_id, target_id=target_id)
        if not unblocked:
            return jsonify({"error": "Nguoi dung nay khong nam trong danh sach chan."}), 404

        return jsonify({"message": "Da bo chan nguoi dung.", "target_user_id": target_id}), 200
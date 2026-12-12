from flask import jsonify, request
from modules.safety_support import get_current_user_id
from modules.safety_support.models.notification import NotificationModel


class NotificationController:
    """[MOD-05][BV-03-01] Xu ly nghiep vu cho BV-03-01: Thong bao & Cau hinh bat/tat nhom thong bao."""

    @staticmethod
    def get_notifications():
        """[MOD-05][BV-03-01] get_notifications."""
        user_id = get_current_user_id()
        if not user_id:
            return jsonify({"error": "Vui long dang nhap."}), 401

        unread_only = request.args.get("unread_only", "false").lower() == "true"
        try:
            limit = min(max(int(request.args.get("limit", 50)), 1), 100)
            offset = max(int(request.args.get("offset", 0)), 0)
        except ValueError:
            return jsonify({"error": "limit hoac offset khong hop le."}), 400

        data = NotificationModel.get_notifications(
            user_id=user_id,
            unread_only=unread_only,
            limit=limit,
            offset=offset,
        )
        return jsonify(data), 200

    @staticmethod
    def mark_as_read(notification_id: int):
        """[MOD-05][BV-03-01] mark_as_read."""
        user_id = get_current_user_id()
        if not user_id:
            return jsonify({"error": "Vui long dang nhap."}), 401

        updated = NotificationModel.mark_as_read(
            user_id=user_id,
            notification_id=notification_id,
        )
        return jsonify({"message": "Da danh dau da doc.", "updated": updated}), 200

    @staticmethod
    def mark_all_as_read():
        """[MOD-05][BV-03-01] mark_all_as_read."""
        user_id = get_current_user_id()
        if not user_id:
            return jsonify({"error": "Vui long dang nhap."}), 401

        updated = NotificationModel.mark_as_read(user_id=user_id)
        return jsonify({"message": "Da danh dau tat ca la da doc.", "updated": updated}), 200

    @staticmethod
    def delete_notification(notification_id: int):
        """[MOD-05][BV-03-01] delete_notification."""
        user_id = get_current_user_id()
        if not user_id:
            return jsonify({"error": "Vui long dang nhap."}), 401

        deleted = NotificationModel.delete_notification(
            user_id=user_id,
            notification_id=notification_id,
        )
        if not deleted:
            return jsonify({"error": "Khong tim thay thong bao de xoa."}), 404

        return jsonify({"message": "Da xoa thong bao.", "ma_thong_bao": notification_id}), 200

    @staticmethod
    def get_settings():
        """[MOD-05][BV-03-01] get_settings."""
        user_id = get_current_user_id()
        if not user_id:
            return jsonify({"error": "Vui long dang nhap."}), 401

        settings = NotificationModel.get_settings(user_id)
        return jsonify({"settings": settings}), 200

    @staticmethod
    def update_setting(group_code: str):
        """[MOD-05][BV-03-01] update_setting."""
        user_id = get_current_user_id()
        if not user_id:
            return jsonify({"error": "Vui long dang nhap."}), 401

        data = request.get_json(silent=True) or {}
        enabled = data.get("bat", data.get("enabled"))
        if not isinstance(enabled, bool):
            return jsonify({"error": "Truong 'bat' phai la kieu true/false."}), 400

        try:
            saved = NotificationModel.update_setting(
                user_id=user_id,
                group_code=group_code.upper(),
                enabled=enabled,
            )
            return jsonify({"message": "Da cap nhat cai dat thong bao.", "setting": saved}), 200
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
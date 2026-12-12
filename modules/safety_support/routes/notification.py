from modules.safety_support import safety_support_bp
from modules.safety_support.controllers.notification import NotificationController


@safety_support_bp.route("/api/notifications", methods=["GET"])
def api_get_notifications():
    """[MOD-05][BV-03-01] Lay danh sach thong bao va so luong chua doc."""
    return NotificationController.get_notifications()


@safety_support_bp.route("/api/notifications/<int:notification_id>/read", methods=["PATCH"])
def api_mark_notification_read(notification_id: int):
    """[MOD-05][BV-03-01] Danh dau 1 thong bao la da doc."""
    return NotificationController.mark_as_read(notification_id)


@safety_support_bp.route("/api/notifications/read-all", methods=["PATCH"])
def api_mark_all_notifications_read():
    """[MOD-05][BV-03-01] Danh dau tat ca thong bao la da doc."""
    return NotificationController.mark_all_as_read()


@safety_support_bp.route("/api/notifications/<int:notification_id>", methods=["DELETE"])
def api_delete_notification(notification_id: int):
    """[MOD-05][BV-03-01] Xoa 1 thong bao."""
    return NotificationController.delete_notification(notification_id)


@safety_support_bp.route("/api/notification-settings", methods=["GET"])
def api_get_notification_settings():
    """[MOD-05][BV-03-01] Lay cau hinh bat/tat cac nhom thong bao."""
    return NotificationController.get_settings()


@safety_support_bp.route("/api/notification-settings/<string:group_code>", methods=["PUT"])
def api_update_notification_setting(group_code: str):
    """[MOD-05][BV-03-01] Bat/tat 1 nhom thong bao (cam tat nhom bat buoc SECURITY)."""
    return NotificationController.update_setting(group_code)
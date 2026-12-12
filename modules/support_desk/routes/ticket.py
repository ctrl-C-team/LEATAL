from modules.support_desk import support_desk_bp
from modules.support_desk.controllers.ticket import SupportTicketController


@support_desk_bp.route("/api/tickets", methods=["GET"])
def api_get_ticket_queue():
    """[MOD-08][HT-01-01] Lay hang doi phieu ho tro (uu tien trang thai va phan hoi moi tu nguoi dung)."""
    return SupportTicketController.get_ticket_queue()


@support_desk_bp.route("/api/tickets/new-replies", methods=["GET"])
def api_get_new_reply_notifications():
    """[MOD-08][HT-01-01] Nhan thong bao cac phieu dang mo co phan hoi moi nhat tu nguoi dung."""
    return SupportTicketController.get_new_reply_notifications()


@support_desk_bp.route("/api/tickets/<int:ticket_id>", methods=["GET"])
def api_get_ticket_detail(ticket_id: int):
    """[MOD-08][HT-01-01] Xem chi tiet phieu ho tro kem lich su trao doi, tep dinh kem va che tai gan day."""
    return SupportTicketController.get_ticket_detail(ticket_id)


@support_desk_bp.route("/api/tickets/<int:ticket_id>/claim", methods=["POST"])
def api_claim_ticket(ticket_id: int):
    """[MOD-08][HT-02-01] Nhan vien ho tro nhan phu trach phieu ('Mới' -> 'Đang xử lý')."""
    return SupportTicketController.claim_ticket(ticket_id)


@support_desk_bp.route("/api/tickets/<int:ticket_id>/reply", methods=["POST"])
def api_reply_ticket(ticket_id: int):
    """[MOD-08][HT-02-01] Gui phan hoi phieu ho tro kem tep dinh kem (neu co) va cap nhat trang thai."""
    return SupportTicketController.reply_ticket(ticket_id)


@support_desk_bp.route("/api/tickets/<int:ticket_id>/status", methods=["PATCH", "POST"])
def api_update_ticket_status(ticket_id: int):
    """[MOD-08][HT-02-01] Cap nhat trang thai phieu ho tro ('Đang xử lý', 'Chờ người dùng', 'Đã đóng')."""
    return SupportTicketController.update_ticket_status(ticket_id)


@support_desk_bp.route("/api/tickets/<int:ticket_id>/escalate", methods=["POST"])
def api_escalate_ticket_to_moderation(ticket_id: int):
    """[MOD-08][HT-02-01] Chuyen phieu ho tro sang bo phan kiem duyet (MOD-06) thanh don khieu nai."""
    return SupportTicketController.escalate_to_moderation(ticket_id)

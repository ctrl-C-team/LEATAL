from modules.safety_support import safety_support_bp
from modules.safety_support.controllers.ticket import TicketController


@safety_support_bp.route("/api/tickets", methods=["POST"])
def api_create_ticket():
    """[MOD-05][BV-04-01] Tao phieu ho tro moi kem tin nhan dau tien va tep dinh kem."""
    return TicketController.create_ticket()


@safety_support_bp.route("/api/tickets", methods=["GET"])
def api_get_user_tickets():
    """[MOD-05][BV-04-01] Lay danh sach phieu ho tro cua nguoi dung."""
    return TicketController.get_user_tickets()


@safety_support_bp.route("/api/tickets/<int:ticket_id>", methods=["GET"])
def api_get_ticket_detail(ticket_id: int):
    """[MOD-05][BV-04-01] Xem chi tiet phieu ho tro kem lich su trao doi va tep dinh kem."""
    return TicketController.get_ticket_detail(ticket_id)


@safety_support_bp.route("/api/tickets/<int:ticket_id>/replies", methods=["POST"])
def api_add_ticket_reply(ticket_id: int):
    """[MOD-05][BV-04-01] Gui them phan hoi trong phieu ho tro dang mo."""
    return TicketController.add_reply(ticket_id)
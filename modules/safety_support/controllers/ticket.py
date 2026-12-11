from flask import jsonify, request
from modules.safety_support import get_current_user_id
from modules.safety_support.models.ticket import TicketModel
from modules.safety_support.services import push_notification


class TicketController:
    """[MOD-05][BV-04-01] Xu ly nghiep vu cho BV-04-01: Tao, theo doi va phan hoi phieu ho tro."""

    @staticmethod
    def create_ticket():
        """[MOD-05][BV-04-01] create_ticket."""
        user_id = get_current_user_id()
        if not user_id:
            return jsonify({"error": "Vui long dang nhap."}), 401

        data = request.get_json(silent=True) or {}

        category = data.get("category", data.get("phan_loai"))
        if not isinstance(category, str) or not category.strip():
            return jsonify({"error": "Thieu phan loai phieu ho tro (phan_loai)."}), 400

        title = data.get("title", data.get("tieu_de"))
        if not isinstance(title, str) or not title.strip():
            return jsonify({"error": "Thieu tieu de phieu ho tro (tieu_de)."}), 400

        content = data.get("content", data.get("noi_dung"))
        if not isinstance(content, str) or not content.strip():
            return jsonify({"error": "Thieu noi dung phieu ho tro (noi_dung)."}), 400

        attachments = data.get("attachments", data.get("tep_dinh_kem"))
        if attachments is not None and not isinstance(attachments, list):
            return jsonify({"error": "Danh sach tep dinh kem phai la mang."}), 400

        try:
            result = TicketModel.create_ticket(
                user_id=user_id,
                category=category.strip(),
                title=title,
                content=content,
                attachments=attachments,
            )
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        ticket_id = result["ticket"]["ma_phieu"]
        try:
            push_notification(
                user_id=user_id,
                group_code="SUPPORT",
                content=f"He thong da tiep nhan phieu ho tro #{ticket_id} cua ban.",
            )
        except Exception:
            pass

        return jsonify({"message": "Da tao phieu ho tro thanh cong.", **result}), 201

    @staticmethod
    def get_user_tickets():
        """[MOD-05][BV-04-01] get_user_tickets."""
        user_id = get_current_user_id()
        if not user_id:
            return jsonify({"error": "Vui long dang nhap."}), 401

        raw_status = request.args.get("status", request.args.get("trang_thai"))
        status = raw_status.strip() if isinstance(raw_status, str) and raw_status.strip() else None

        try:
            limit = min(max(int(request.args.get("limit", 50)), 1), 100)
            offset = max(int(request.args.get("offset", 0)), 0)
        except ValueError:
            return jsonify({"error": "limit hoac offset khong hop le."}), 400

        try:
            tickets = TicketModel.get_user_tickets(
                user_id=user_id,
                status=status,
                limit=limit,
                offset=offset,
            )
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        return jsonify({"tickets": tickets, "total": len(tickets)}), 200

    @staticmethod
    def get_ticket_detail(ticket_id: int):
        """[MOD-05][BV-04-01] get_ticket_detail."""
        user_id = get_current_user_id()
        if not user_id:
            return jsonify({"error": "Vui long dang nhap."}), 401

        detail = TicketModel.get_ticket_detail(
            user_id=user_id,
            ticket_id=ticket_id,
        )
        if not detail:
            return jsonify({"error": "Khong tim thay phieu ho tro."}), 404

        return jsonify(detail), 200

    @staticmethod
    def add_reply(ticket_id: int):
        """[MOD-05][BV-04-01] add_reply."""
        user_id = get_current_user_id()
        if not user_id:
            return jsonify({"error": "Vui long dang nhap."}), 401

        data = request.get_json(silent=True) or {}

        content = data.get("content", data.get("noi_dung"))
        if not isinstance(content, str) or not content.strip():
            return jsonify({"error": "Thieu noi dung phan hoi (noi_dung)."}), 400

        attachments = data.get("attachments", data.get("tep_dinh_kem"))
        if attachments is not None and not isinstance(attachments, list):
            return jsonify({"error": "Danh sach tep dinh kem phai la mang."}), 400

        try:
            result = TicketModel.add_user_reply(
                user_id=user_id,
                ticket_id=ticket_id,
                content=content,
                attachments=attachments,
            )
        except LookupError as e:
            return jsonify({"error": str(e)}), 404
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        return jsonify({"message": "Da gui phan hoi thanh cong.", **result}), 201
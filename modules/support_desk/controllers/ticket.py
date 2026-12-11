from flask import jsonify, request
from modules.support_desk.models.ticket import SupportTicketModel
from modules.support_desk.services import notify_user_safe, require_support_agent


class SupportTicketController:
    """[MOD-08][HT-01-01][HT-02-01] Xu ly nghiep vu cho MOD-08: Hang doi phieu ho tro, trao doi, cap nhat trang thai va chuyen kiem duyet."""

    @staticmethod
    def get_ticket_queue():
        """[MOD-08][HT-01-01] Tra cuu hang doi phieu ho tro (co loc theo phan hoi moi tu nguoi dung)."""
        admin, error_response = require_support_agent()
        if error_response:
            return error_response

        raw_status = request.args.get("status", request.args.get("trang_thai"))
        status = (
            raw_status.strip()
            if isinstance(raw_status, str) and raw_status.strip()
            else None
        )

        raw_category = request.args.get("category", request.args.get("phan_loai"))
        category = (
            raw_category.strip()
            if isinstance(raw_category, str) and raw_category.strip()
            else None
        )

        assigned_admin_id = None
        unassigned_only = False

        raw_assigned = request.args.get(
            "assigned_to",
            request.args.get(
                "assigned_admin_id",
                request.args.get("ma_quan_tri_vien_phu_trach"),
            ),
        )
        if isinstance(raw_assigned, str) and raw_assigned.strip():
            assigned_val = raw_assigned.strip().lower()
            if assigned_val == "me":
                assigned_admin_id = admin["ma_quan_tri_vien"]
            elif assigned_val == "unassigned":
                unassigned_only = True
            else:
                try:
                    assigned_admin_id = int(assigned_val)
                except ValueError:
                    return jsonify({"error": "assigned_to khong hop le."}), 400

        raw_unassigned = request.args.get("unassigned_only")
        if isinstance(raw_unassigned, str) and raw_unassigned.strip().lower() in ("1", "true", "yes"):
            unassigned_only = True

        raw_new_reply = request.args.get("has_new_reply", request.args.get("co_phan_hoi_moi"))
        has_new_reply = (
            isinstance(raw_new_reply, str)
            and raw_new_reply.strip().lower() in ("1", "true", "yes")
        )

        raw_keyword = request.args.get(
            "keyword",
            request.args.get("q", request.args.get("tieu_de")),
        )
        keyword = (
            raw_keyword.strip()
            if isinstance(raw_keyword, str) and raw_keyword.strip()
            else None
        )

        try:
            limit = min(max(int(request.args.get("limit", 50)), 1), 100)
            offset = max(int(request.args.get("offset", 0)), 0)
        except ValueError:
            return jsonify({"error": "limit hoac offset khong hop le."}), 400

        try:
            tickets = SupportTicketModel.get_ticket_queue(
                status=status,
                category=category,
                assigned_admin_id=assigned_admin_id,
                unassigned_only=unassigned_only,
                has_new_reply=has_new_reply,
                keyword=keyword,
                limit=limit,
                offset=offset,
            )
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        return jsonify({"tickets": tickets, "total": len(tickets)}), 200

    @staticmethod
    def get_new_reply_notifications():
        """[MOD-08][HT-01-01] Nhan danh sach thong bao phan hoi moi tu nguoi dung."""
        admin, error_response = require_support_agent()
        if error_response:
            return error_response

        scope = (request.args.get("scope") or "me").strip().lower()
        if scope == "all":
            assigned_admin_id = None
            include_unassigned = True
        elif scope == "mine_only":
            assigned_admin_id = admin["ma_quan_tri_vien"]
            include_unassigned = False
        elif scope == "me":
            assigned_admin_id = admin["ma_quan_tri_vien"]
            include_unassigned = True
        else:
            return jsonify({"error": "scope chi chap nhan: me, mine_only, all."}), 400

        try:
            limit = min(max(int(request.args.get("limit", 50)), 1), 100)
            offset = max(int(request.args.get("offset", 0)), 0)
        except ValueError:
            return jsonify({"error": "limit hoac offset khong hop le."}), 400

        result = SupportTicketModel.get_new_reply_notifications(
            assigned_admin_id=assigned_admin_id,
            include_unassigned=include_unassigned,
            limit=limit,
            offset=offset,
        )
        return jsonify(result), 200

    @staticmethod
    def get_ticket_detail(ticket_id: int):
        """[MOD-08][HT-01-01] get_ticket_detail."""
        _, error_response = require_support_agent()
        if error_response:
            return error_response

        detail = SupportTicketModel.get_ticket_detail(ticket_id=ticket_id)
        if not detail:
            return jsonify({"error": "Khong tim thay phieu ho tro."}), 404

        return jsonify(detail), 200

    @staticmethod
    def claim_ticket(ticket_id: int):
        """[MOD-08][HT-02-01] claim_ticket."""
        admin, error_response = require_support_agent()
        if error_response:
            return error_response

        try:
            updated = SupportTicketModel.claim_ticket(
                ticket_id=ticket_id,
                admin_id=admin["ma_quan_tri_vien"],
                is_super_admin=bool(admin["la_super_admin"]),
            )
        except LookupError as e:
            return jsonify({"error": str(e)}), 404
        except PermissionError as e:
            return jsonify({"error": str(e)}), 403
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        return jsonify({"message": "Da nhan phu trach phieu ho tro.", "ticket": updated}), 200

    @staticmethod
    def reply_ticket(ticket_id: int):
        """[MOD-08][HT-02-01] reply_ticket."""
        admin, error_response = require_support_agent()
        if error_response:
            return error_response

        raw_data = request.get_json(silent=True)
        data = raw_data if isinstance(raw_data, dict) else {}

        content = data.get("content", data.get("noi_dung"))
        if not isinstance(content, str) or not content.strip():
            return jsonify({"error": "Thieu noi dung phan hoi (noi_dung)."}), 400

        raw_next_status = data.get("next_status", data.get("trang_thai"))
        if raw_next_status is None:
            next_status = "Chờ người dùng"
        elif isinstance(raw_next_status, str):
            next_status = raw_next_status.strip() or "Chờ người dùng"
        else:
            return jsonify({"error": "trang_thai sau phan hoi khong hop le."}), 400

        attachments = data.get("attachments", data.get("tep_dinh_kem"))

        try:
            result = SupportTicketModel.reply_ticket(
                ticket_id=ticket_id,
                admin_id=admin["ma_quan_tri_vien"],
                is_super_admin=bool(admin["la_super_admin"]),
                content=content,
                next_status=next_status,
                attachments=attachments,
            )
        except LookupError as e:
            return jsonify({"error": str(e)}), 404
        except PermissionError as e:
            return jsonify({"error": str(e)}), 403
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        ticket_info = result["ticket"]
        if ticket_info["trang_thai"] == "Đã đóng":
            notif_content = f"Phieu ho tro #{ticket_id} cua ban da duoc phan hoi va dong."
        else:
            notif_content = f"Phieu ho tro #{ticket_id} cua ban vua co phan hoi moi tu bo phan ho tro."

        notify_user_safe(
            user_id=ticket_info["ma_nguoi_dung"],
            group_code="SUPPORT",
            content=notif_content,
        )

        return jsonify({"message": "Da gui phan hoi phieu ho tro thanh cong.", **result}), 201

    @staticmethod
    def update_ticket_status(ticket_id: int):
        """[MOD-08][HT-02-01] update_ticket_status."""
        admin, error_response = require_support_agent()
        if error_response:
            return error_response

        raw_data = request.get_json(silent=True)
        data = raw_data if isinstance(raw_data, dict) else {}

        new_status = data.get(
            "status",
            data.get("new_status", data.get("trang_thai")),
        )
        if not isinstance(new_status, str) or not new_status.strip():
            return jsonify({"error": "Thieu trang thai cap nhat (trang_thai)."}), 400
        new_status = new_status.strip()

        raw_note = data.get("note", data.get("ghi_chu", data.get("noi_dung")))
        if raw_note is not None and not isinstance(raw_note, str):
            return jsonify({"error": "ghi_chu phai la chuoi ky tu."}), 400

        try:
            result = SupportTicketModel.update_ticket_status(
                ticket_id=ticket_id,
                admin_id=admin["ma_quan_tri_vien"],
                is_super_admin=bool(admin["la_super_admin"]),
                new_status=new_status,
                note=raw_note,
            )
        except LookupError as e:
            return jsonify({"error": str(e)}), 404
        except PermissionError as e:
            return jsonify({"error": str(e)}), 403
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        ticket_info = result["ticket"]
        notify_user_safe(
            user_id=ticket_info["ma_nguoi_dung"],
            group_code="SUPPORT",
            content=f"Phieu ho tro #{ticket_id} cua ban da chuyen sang trang thai '{new_status}'.",
        )

        return jsonify({"message": "Da cap nhat trang thai phieu ho tro.", **result}), 200

    @staticmethod
    def escalate_to_moderation(ticket_id: int):
        """[MOD-08][HT-02-01] escalate_to_moderation."""
        admin, error_response = require_support_agent()
        if error_response:
            return error_response

        raw_data = request.get_json(silent=True)
        data = raw_data if isinstance(raw_data, dict) else {}

        raw_sanction_id = data.get(
            "sanction_log_id",
            data.get("ma_nhat_ky_bi_khieu_nai", data.get("ma_nhat_ky")),
        )
        if isinstance(raw_sanction_id, bool) or raw_sanction_id is None:
            return jsonify({"error": "Thieu ma nhat ky che tai can khieu nai (ma_nhat_ky_bi_khieu_nai)."}), 400
        try:
            sanction_log_id = int(raw_sanction_id)
        except (TypeError, ValueError):
            return jsonify({"error": "ma_nhat_ky_bi_khieu_nai khong hop le."}), 400

        appeal_content = data.get(
            "appeal_content",
            data.get("noi_dung_khieu_nai", data.get("noi_dung")),
        )
        if not isinstance(appeal_content, str) or not appeal_content.strip():
            return jsonify({"error": "Thieu noi dung chuyen khieu nai (noi_dung_khieu_nai)."}), 400

        raw_note = data.get("note", data.get("ghi_chu"))
        if raw_note is not None and not isinstance(raw_note, str):
            return jsonify({"error": "ghi_chu phai la chuoi ky tu."}), 400

        try:
            result = SupportTicketModel.escalate_to_moderation(
                ticket_id=ticket_id,
                admin_id=admin["ma_quan_tri_vien"],
                is_super_admin=bool(admin["la_super_admin"]),
                sanction_log_id=sanction_log_id,
                appeal_content=appeal_content,
                note=raw_note,
            )
        except LookupError as e:
            return jsonify({"error": str(e)}), 404
        except PermissionError as e:
            return jsonify({"error": str(e)}), 403
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        ticket_info = result["ticket"]
        appeal_info = result["appeal"]
        notify_user_safe(
            user_id=ticket_info["ma_nguoi_dung"],
            group_code="SECURITY",
            content=(
                f"Phieu ho tro #{ticket_id} cua ban da duoc chuyen sang bo phan kiem duyet "
                f"(Don khieu nai #{appeal_info['ma_khieu_nai']})."
            ),
        )

        return jsonify(
            {
                "message": "Da chuyen phieu ho tro sang bo phan kiem duyet (MOD-06).",
                **result,
            }
        ), 201
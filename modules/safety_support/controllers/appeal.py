from flask import jsonify, request
from modules.safety_support import get_current_user_id
from modules.safety_support.models.appeal import AppealModel
from modules.safety_support.services import push_notification


class AppealController:
    """[MOD-05][BV-04-01] Xu ly nghiep vu cho BV-04-02: Xem che tai, gui va theo doi khieu nai che tai."""

    @staticmethod
    def get_user_sanctions():
        """[MOD-05][BV-04-01] get_user_sanctions."""
        user_id = get_current_user_id()
        if not user_id:
            return jsonify({"error": "Vui long dang nhap."}), 401

        try:
            limit = min(max(int(request.args.get("limit", 50)), 1), 100)
            offset = max(int(request.args.get("offset", 0)), 0)
        except ValueError:
            return jsonify({"error": "limit hoac offset khong hop le."}), 400

        sanctions = AppealModel.get_user_sanctions(
            user_id=user_id,
            limit=limit,
            offset=offset,
        )
        return jsonify({"sanctions": sanctions, "total": len(sanctions)}), 200

    @staticmethod
    def create_appeal():
        """[MOD-05][BV-04-01] create_appeal."""
        user_id = get_current_user_id()
        if not user_id:
            return jsonify({"error": "Vui long dang nhap."}), 401

        data = request.get_json(silent=True) or {}

        raw_sanction_id = data.get(
            "sanction_log_id",
            data.get("ma_nhat_ky_bi_khieu_nai", data.get("ma_nhat_ky")),
        )
        try:
            sanction_log_id = int(raw_sanction_id)
        except (TypeError, ValueError):
            return jsonify({"error": "sanction_log_id khong hop le."}), 400

        content = data.get("content", data.get("noi_dung"))
        if not isinstance(content, str) or not content.strip():
            return jsonify({"error": "Thieu noi dung khieu nai (noi_dung)."}), 400

        raw_ticket_id = data.get(
            "ticket_id",
            data.get("ma_phieu_ho_tro_chuyen_tu", data.get("ma_phieu")),
        )
        ticket_id = None
        if raw_ticket_id is not None:
            try:
                ticket_id = int(raw_ticket_id)
            except (TypeError, ValueError):
                return jsonify({"error": "ticket_id khong hop le."}), 400

        title = data.get("title", data.get("tieu_de"))
        if title is not None and not isinstance(title, str):
            return jsonify({"error": "Tieu de phieu (tieu_de) phai la chuoi ky tu."}), 400

        attachments = data.get("attachments", data.get("tep_dinh_kem"))
        if attachments is not None and not isinstance(attachments, list):
            return jsonify({"error": "Danh sach tep dinh kem phai la mang."}), 400

        try:
            result = AppealModel.create_appeal(
                user_id=user_id,
                sanction_log_id=sanction_log_id,
                content=content,
                ticket_id=ticket_id,
                title=title,
                attachments=attachments,
            )
        except LookupError as e:
            return jsonify({"error": str(e)}), 404
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        appeal_id = result["appeal"]["ma_khieu_nai"]
        try:
            push_notification(
                user_id=user_id,
                group_code="SECURITY",
                content=f"He thong da tiep nhan khieu nai che tai #{appeal_id} cua ban.",
            )
        except Exception:
            pass

        return jsonify({"message": "Da gui khieu nai che tai thanh cong.", **result}), 201

    @staticmethod
    def get_user_appeals():
        """[MOD-05][BV-04-01] get_user_appeals."""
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
            appeals = AppealModel.get_user_appeals(
                user_id=user_id,
                status=status,
                limit=limit,
                offset=offset,
            )
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        return jsonify({"appeals": appeals, "total": len(appeals)}), 200

    @staticmethod
    def get_appeal_detail(appeal_id: int):
        """[MOD-05][BV-04-01] get_appeal_detail."""
        user_id = get_current_user_id()
        if not user_id:
            return jsonify({"error": "Vui long dang nhap."}), 401

        detail = AppealModel.get_appeal_detail(
            user_id=user_id,
            appeal_id=appeal_id,
        )
        if not detail:
            return jsonify({"error": "Khong tim thay khieu nai che tai."}), 404

        return jsonify(detail), 200
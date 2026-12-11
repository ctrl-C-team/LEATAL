from flask import jsonify, request
from modules.moderation.models.appeal import ModerationAppealModel
from modules.moderation.services import notify_user_safe, require_moderator


class ModerationAppealController:
    """[MOD-06][KD-05-01] Xu ly nghiep vu: Hang doi khieu nai che tai, xem chi tiet va ra quyet dinh."""

    @staticmethod
    def get_appeal_queue():
        """[MOD-06][KD-05-01] get_appeal_queue."""
        _, error_response = require_moderator()
        if error_response:
            return error_response

        raw_status = request.args.get("status", request.args.get("trang_thai"))
        status = (
            raw_status.strip()
            if isinstance(raw_status, str) and raw_status.strip()
            else None
        )

        raw_decision = request.args.get("decision", request.args.get("quyet_dinh"))
        decision = (
            raw_decision.strip()
            if isinstance(raw_decision, str) and raw_decision.strip()
            else None
        )

        try:
            limit = min(max(int(request.args.get("limit", 50)), 1), 100)
            offset = max(int(request.args.get("offset", 0)), 0)
        except ValueError:
            return jsonify({"error": "limit hoac offset khong hop le."}), 400

        try:
            appeals = ModerationAppealModel.get_appeal_queue(
                status=status,
                decision=decision,
                limit=limit,
                offset=offset,
            )
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        return jsonify({"appeals": appeals, "total": len(appeals)}), 200

    @staticmethod
    def get_appeal_detail(appeal_id: int):
        """[MOD-06][KD-05-01] get_appeal_detail."""
        _, error_response = require_moderator()
        if error_response:
            return error_response

        detail = ModerationAppealModel.get_appeal_detail(appeal_id=appeal_id)
        if not detail:
            return jsonify({"error": "Khong tim thay don khieu nai."}), 404

        return jsonify(detail), 200

    @staticmethod
    def resolve_appeal(appeal_id: int):
        """[MOD-06][KD-05-01] resolve_appeal."""
        admin, error_response = require_moderator()
        if error_response:
            return error_response

        raw_data = request.get_json(silent=True)
        data = raw_data if isinstance(raw_data, dict) else {}

        decision = data.get("decision", data.get("quyet_dinh"))
        if not isinstance(decision, str) or not decision.strip():
            return jsonify({"error": "Thieu quyet dinh xu ly khieu nai (quyet_dinh)."}), 400
        decision = decision.strip()

        decision_reason = data.get(
            "decision_reason",
            data.get(
                "reason",
                data.get("ly_do_quyet_dinh", data.get("ly_do")),
            ),
        )
        if not isinstance(decision_reason, str) or not decision_reason.strip():
            return jsonify({"error": "Thieu ly do quyet dinh (ly_do_quyet_dinh)."}), 400

        raw_new_measure = data.get("new_measure", data.get("bien_phap_moi"))
        if raw_new_measure is None:
            new_measure = None
        elif isinstance(raw_new_measure, str):
            new_measure = raw_new_measure.strip() or None
        else:
            return jsonify({"error": "bien_phap_moi khong hop le."}), 400

        expires_at = data.get("expires_at", data.get("ngay_het_han"))

        try:
            result = ModerationAppealModel.resolve_appeal(
                appeal_id=appeal_id,
                admin_id=admin["ma_quan_tri_vien"],
                is_super_admin=bool(admin["la_super_admin"]),
                decision=decision,
                decision_reason=decision_reason,
                new_measure=new_measure,
                expires_at=expires_at,
            )
        except LookupError as e:
            return jsonify({"error": str(e)}), 404
        except PermissionError as e:
            return jsonify({"error": str(e)}), 403
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        target_user_id = result.pop("target_user_id", None)
        if target_user_id is not None:
            if decision == "Giữ nguyên":
                notif_content = (
                    f"Don khieu nai #{appeal_id} cua ban da duoc xem xet voi ket qua: "
                    f"Giu nguyen che tai."
                )
            elif decision == "Giảm nhẹ":
                notif_content = (
                    f"Don khieu nai #{appeal_id} cua ban da duoc chap nhan giam nhe che tai "
                    f"sang muc '{new_measure}'."
                )
            else:
                notif_content = (
                    f"Don khieu nai #{appeal_id} cua ban da duoc chap nhan va go che tai."
                )

            notify_user_safe(
                user_id=target_user_id,
                group_code="SECURITY",
                content=notif_content,
            )

        return jsonify({"message": "Da giai quyet don khieu nai thanh cong.", **result}), 200
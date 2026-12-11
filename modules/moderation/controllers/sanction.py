from flask import jsonify, request
from modules.moderation.models.sanction import ModerationSanctionModel
from modules.moderation.services import notify_user_safe, require_moderator


class ModerationSanctionController:
    """[MOD-06][KD-04-01][KD-04-02][KD-06-01] Xu ly nghiep vu: Quan ly che tai, nhat ky kiem duyet va duyet khoa vinh vien."""

    @staticmethod
    def _parse_bool_query(value: str | None) -> bool:
        return isinstance(value, str) and value.strip().lower() in ("1", "true", "yes")

    @staticmethod
    def _parse_bool_body(value) -> bool | None:
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in ("1", "true", "yes"):
                return True
            if normalized in ("0", "false", "no"):
                return False
        return None

    @staticmethod
    def get_sanction_logs():
        """[MOD-06][KD-06-01] get_sanction_logs."""
        _, error_response = require_moderator()
        if error_response:
            return error_response

        user_id = None
        raw_user_id = request.args.get(
            "user_id",
            request.args.get(
                "ma_nguoi_dung",
                request.args.get("ma_tai_khoan_bi_xu_ly"),
            ),
        )
        if isinstance(raw_user_id, str) and raw_user_id.strip():
            try:
                user_id = int(raw_user_id.strip())
            except ValueError:
                return jsonify({"error": "user_id khong hop le."}), 400

        raw_measure = request.args.get("measure", request.args.get("bien_phap"))
        measure = (
            raw_measure.strip()
            if isinstance(raw_measure, str) and raw_measure.strip()
            else None
        )

        pending_permanent_ban = ModerationSanctionController._parse_bool_query(
            request.args.get("pending_permanent_ban")
        )
        active_only = ModerationSanctionController._parse_bool_query(
            request.args.get("active_only")
        )

        try:
            limit = min(max(int(request.args.get("limit", 50)), 1), 100)
            offset = max(int(request.args.get("offset", 0)), 0)
        except ValueError:
            return jsonify({"error": "limit hoac offset khong hop le."}), 400

        try:
            sanctions = ModerationSanctionModel.get_sanction_logs(
                user_id=user_id,
                measure=measure,
                pending_permanent_ban=pending_permanent_ban,
                active_only=active_only,
                limit=limit,
                offset=offset,
            )
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        return jsonify({"sanctions": sanctions, "total": len(sanctions)}), 200

    @staticmethod
    def get_sanction_detail(log_id: int):
        """[MOD-06][KD-06-01] get_sanction_detail."""
        _, error_response = require_moderator()
        if error_response:
            return error_response

        detail = ModerationSanctionModel.get_sanction_detail(log_id=log_id)
        if not detail:
            return jsonify({"error": "Khong tim thay ban ghi che tai."}), 404

        return jsonify(detail), 200

    @staticmethod
    def create_manual_sanction():
        """[MOD-06][KD-04-01] create_manual_sanction."""
        admin, error_response = require_moderator()
        if error_response:
            return error_response

        raw_data = request.get_json(silent=True)
        data = raw_data if isinstance(raw_data, dict) else {}

        raw_target_id = data.get(
            "target_user_id",
            data.get(
                "user_id",
                data.get("ma_tai_khoan_bi_xu_ly", data.get("ma_nguoi_dung")),
            ),
        )
        if isinstance(raw_target_id, bool) or raw_target_id is None:
            return jsonify({"error": "Thieu ma tai khoan can xu ly (ma_tai_khoan_bi_xu_ly)."}), 400
        try:
            target_user_id = int(raw_target_id)
        except (TypeError, ValueError):
            return jsonify({"error": "ma_tai_khoan_bi_xu_ly khong hop le."}), 400

        measure = data.get("measure", data.get("bien_phap"))
        if not isinstance(measure, str) or not measure.strip():
            return jsonify({"error": "Thieu bien phap che tai (bien_phap)."}), 400
        measure = measure.strip()

        reason = data.get("reason", data.get("ly_do"))
        if not isinstance(reason, str) or not reason.strip():
            return jsonify({"error": "Thieu ly do che tai (ly_do)."}), 400

        expires_at = data.get("expires_at", data.get("ngay_het_han"))

        try:
            result = ModerationSanctionModel.create_manual_sanction(
                target_user_id=target_user_id,
                admin_id=admin["ma_quan_tri_vien"],
                is_super_admin=bool(admin["la_super_admin"]),
                measure=measure,
                reason=reason,
                expires_at=expires_at,
            )
        except LookupError as e:
            return jsonify({"error": str(e)}), 404
        except PermissionError as e:
            return jsonify({"error": str(e)}), 403
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        if measure != "Đề xuất khóa vĩnh viễn":
            notify_user_safe(
                user_id=target_user_id,
                group_code="SECURITY",
                content=f"Tai khoan cua ban vua nhan bien phap '{measure}' tu bo phan kiem duyet.",
            )

        return jsonify({"message": "Da ap dung che tai thanh cong.", **result}), 201

    @staticmethod
    def review_permanent_ban_proposal(proposal_log_id: int):
        """[MOD-06][KD-04-01] review_permanent_ban_proposal."""
        admin, error_response = require_moderator()
        if error_response:
            return error_response

        raw_data = request.get_json(silent=True)
        data = raw_data if isinstance(raw_data, dict) else {}

        raw_approve = data.get("approve", data.get("phe_duyet"))
        approve = ModerationSanctionController._parse_bool_body(raw_approve)
        if approve is None:
            return jsonify({"error": "Thieu hoac sai gia tri phe duyet (approve: true/false)."}), 400

        reason = data.get("reason", data.get("ly_do"))
        if not isinstance(reason, str) or not reason.strip():
            return jsonify({"error": "Thieu ly do phe duyet (ly_do)."}), 400

        raw_fallback = data.get("fallback_measure", data.get("bien_phap_thay_the"))
        if raw_fallback is None:
            fallback_measure = None
        elif isinstance(raw_fallback, str):
            fallback_measure = raw_fallback.strip() or None
        else:
            return jsonify({"error": "bien_phap_thay_the khong hop le."}), 400

        expires_at = data.get("expires_at", data.get("ngay_het_han"))

        try:
            result = ModerationSanctionModel.review_permanent_ban_proposal(
                proposal_log_id=proposal_log_id,
                admin_id=admin["ma_quan_tri_vien"],
                is_super_admin=bool(admin["la_super_admin"]),
                approve=approve,
                reason=reason,
                fallback_measure=fallback_measure,
                expires_at=expires_at,
            )
        except LookupError as e:
            return jsonify({"error": str(e)}), 404
        except PermissionError as e:
            return jsonify({"error": str(e)}), 403
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        log_info = result["moderation_log"]
        final_measure = log_info["bien_phap"]
        target_user_id = log_info["ma_tai_khoan_bi_xu_ly"]

        if final_measure not in ("Bác báo cáo", "Gỡ chế tài"):
            notify_user_safe(
                user_id=target_user_id,
                group_code="SECURITY",
                content=f"Tai khoan cua ban vua nhan quyet dinh '{final_measure}' tu quan tri vien.",
            )

        msg = (
            "Da phe duyet khoa vinh vien tai khoan."
            if approve
            else f"Da tu choi de xuat khoa vinh vien va ghi nhan '{final_measure}'."
        )
        return jsonify({"message": msg, **result}), 200

    @staticmethod
    def lift_sanction(log_id: int):
        """[MOD-06][KD-04-02] lift_sanction."""
        admin, error_response = require_moderator()
        if error_response:
            return error_response

        raw_data = request.get_json(silent=True)
        data = raw_data if isinstance(raw_data, dict) else {}

        reason = data.get("reason", data.get("ly_do"))
        if not isinstance(reason, str) or not reason.strip():
            return jsonify({"error": "Thieu ly do go che tai (ly_do)."}), 400

        try:
            result = ModerationSanctionModel.lift_sanction(
                log_id=log_id,
                admin_id=admin["ma_quan_tri_vien"],
                is_super_admin=bool(admin["la_super_admin"]),
                reason=reason,
            )
        except LookupError as e:
            return jsonify({"error": str(e)}), 404
        except PermissionError as e:
            return jsonify({"error": str(e)}), 403
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        log_info = result["moderation_log"]
        notify_user_safe(
            user_id=log_info["ma_tai_khoan_bi_xu_ly"],
            group_code="SECURITY",
            content=(
                f"Che tai '{result['original_measure']}' tren tai khoan cua ban "
                f"da duoc cap nhat trang thai '{log_info['bien_phap']}'."
            ),
        )

        return jsonify({"message": "Da go che tai thanh cong.", **result}), 200
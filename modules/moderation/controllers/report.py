from flask import jsonify, request
from modules.moderation.models.report import ModerationReportModel
from modules.moderation.services import notify_user_safe, require_moderator


class ModerationReportController:
    """[MOD-06][KD-02-01][KD-03-01][KD-04-01] Xu ly nghiep vu: Hang doi bao cao vi pham, nhan xu ly va ra quyet dinh."""

    @staticmethod
    def get_report_queue():
        """[MOD-06][KD-02-01] get_report_queue."""
        admin, error_response = require_moderator()
        if error_response:
            return error_response

        raw_status = request.args.get("status", request.args.get("trang_thai"))
        status = (
            raw_status.strip()
            if isinstance(raw_status, str) and raw_status.strip()
            else None
        )

        raw_severity = request.args.get("severity", request.args.get("muc_do"))
        severity = (
            raw_severity.strip()
            if isinstance(raw_severity, str) and raw_severity.strip()
            else None
        )

        assigned_admin_id = None
        unassigned_only = False

        raw_assigned = request.args.get(
            "assigned_to",
            request.args.get(
                "assigned_admin_id",
                request.args.get("ma_quan_tri_vien_nhan"),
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

        try:
            limit = min(max(int(request.args.get("limit", 50)), 1), 100)
            offset = max(int(request.args.get("offset", 0)), 0)
        except ValueError:
            return jsonify({"error": "limit hoac offset khong hop le."}), 400

        try:
            reports = ModerationReportModel.get_report_queue(
                status=status,
                severity=severity,
                assigned_admin_id=assigned_admin_id,
                unassigned_only=unassigned_only,
                limit=limit,
                offset=offset,
            )
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        return jsonify({"reports": reports, "total": len(reports)}), 200

    @staticmethod
    def get_report_detail(report_id: int):
        """[MOD-06][KD-03-01] get_report_detail."""
        _, error_response = require_moderator()
        if error_response:
            return error_response

        detail = ModerationReportModel.get_report_detail(report_id=report_id)
        if not detail:
            return jsonify({"error": "Khong tim thay bao cao vi pham."}), 404

        return jsonify(detail), 200

    @staticmethod
    def claim_report(report_id: int):
        """[MOD-06][KD-02-01] claim_report."""
        admin, error_response = require_moderator()
        if error_response:
            return error_response

        try:
            updated = ModerationReportModel.claim_report(
                report_id=report_id,
                admin_id=admin["ma_quan_tri_vien"],
            )
        except LookupError as e:
            return jsonify({"error": str(e)}), 404
        except PermissionError as e:
            return jsonify({"error": str(e)}), 403
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        return jsonify({"message": "Da nhan xu ly bao cao vi pham.", "report": updated}), 200

    @staticmethod
    def resolve_report(report_id: int):
        """[MOD-06][KD-04-01] resolve_report."""
        admin, error_response = require_moderator()
        if error_response:
            return error_response

        data = request.get_json(silent=True) or {}

        measure = data.get("measure", data.get("bien_phap"))
        if not isinstance(measure, str) or not measure.strip():
            return jsonify({"error": "Thieu bien phap xu ly (bien_phap)."}), 400
        measure = measure.strip()

        reason = data.get("reason", data.get("ly_do"))
        if not isinstance(reason, str) or not reason.strip():
            return jsonify({"error": "Thieu ly do quyet dinh (ly_do)."}), 400

        expires_at = data.get("expires_at", data.get("ngay_het_han"))

        try:
            result = ModerationReportModel.resolve_report(
                report_id=report_id,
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

        report_info = result["report"]
        reporter_id = report_info["ma_nguoi_bao_cao"]
        target_user_id = report_info["ma_nguoi_bi_bao_cao"]

        if measure == "Bác báo cáo":
            notify_user_safe(
                user_id=reporter_id,
                group_code="SECURITY",
                content=f"Bao cao vi pham #{report_id} cua ban da duoc xem xet va khong du co so xu phat.",
            )
        else:
            notify_user_safe(
                user_id=reporter_id,
                group_code="SECURITY",
                content=f"Bao cao vi pham #{report_id} cua ban da duoc kiem duyet va xu ly.",
            )

        if measure not in ("Bác báo cáo", "Đề xuất khóa vĩnh viễn"):
            notify_user_safe(
                user_id=target_user_id,
                group_code="SECURITY",
                content=f"Tai khoan cua ban vua nhan bien phap '{measure}' tu bo phan kiem duyet.",
            )

        return jsonify({"message": "Da ra quyet dinh xu ly bao cao thanh cong.", **result}), 200
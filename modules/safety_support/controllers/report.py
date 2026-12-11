from flask import jsonify, request, session
from modules.safety_support import get_current_user_id
from modules.safety_support.models.report import ReportModel
from modules.safety_support.services import push_notification


class ReportController:
    """[MOD-05][BV-01-01][BV-01-02] Xu ly nghiep vu cho BV-01-01 (Bao cao vi pham) va BV-01-02 (Lich su bao cao)."""

    @staticmethod
    def get_reasons():
        """[MOD-05][BV-01-01] get_reasons."""
        user_id = get_current_user_id()
        if not user_id:
            return jsonify({"error": "Vui long dang nhap."}), 401

        reasons = ReportModel.get_active_reasons()
        return jsonify({"reasons": reasons, "total": len(reasons)}), 200

    @staticmethod
    def create_report():
        """[MOD-05][BV-01-01] create_report."""
        user_id = get_current_user_id()
        if not user_id:
            return jsonify({"error": "Vui long dang nhap."}), 401

        data = request.get_json(silent=True) or {}

        raw_target = data.get("target_user_id", data.get("ma_nguoi_bi_bao_cao"))
        try:
            target_id = int(raw_target)
        except (TypeError, ValueError):
            return jsonify({"error": "target_user_id khong hop le."}), 400

        reason_code = data.get("reason_code", data.get("ma_ly_do"))
        if not isinstance(reason_code, str) or not reason_code.strip():
            return jsonify({"error": "Thieu ma ly do bao cao (reason_code)."}), 400
        reason_code = reason_code.strip()

        raw_session_id = data.get("session_id", data.get("ma_phien"))
        session_id = None
        if raw_session_id is not None:
            try:
                session_id = int(raw_session_id)
            except (TypeError, ValueError):
                return jsonify({"error": "session_id khong hop le."}), 400

        raw_conv_id = data.get("conversation_id", data.get("ma_cuoc_tro_chuyen"))
        conversation_id = None
        if raw_conv_id is not None:
            try:
                conversation_id = int(raw_conv_id)
            except (TypeError, ValueError):
                return jsonify({"error": "conversation_id khong hop le."}), 400

        raw_login_id = data.get(
            "login_session_id",
            data.get("ma_phien_dang_nhap", session.get("ma_phien_dang_nhap")),
        )
        login_session_id = None
        if raw_login_id is not None:
            try:
                login_session_id = int(raw_login_id)
            except (TypeError, ValueError):
                return jsonify({"error": "login_session_id khong hop le."}), 400

        description = data.get("description", data.get("mo_ta"))
        if description is not None:
            if not isinstance(description, str):
                return jsonify({"error": "Mo ta (description) phai la chuoi ky tu."}), 400
            description = description.strip() or None

        evidences = data.get("evidences", data.get("bang_chung"))
        if evidences is not None and not isinstance(evidences, list):
            return jsonify({"error": "Danh sach bang chung (evidences) phai la mang."}), 400

        try:
            result = ReportModel.create_report(
                reporter_id=user_id,
                target_id=target_id,
                reason_code=reason_code,
                session_id=session_id,
                conversation_id=conversation_id,
                login_session_id=login_session_id,
                description=description,
                evidences=evidences,
            )
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        report_id = result["report"]["ma_bao_cao"]
        try:
            push_notification(
                user_id=user_id,
                group_code="SECURITY",
                content=f"He thong da tiep nhan bao cao vi pham #{report_id} cua ban.",
            )
        except Exception:
            pass

        return jsonify({"message": "Da gui bao cao vi pham thanh cong.", **result}), 201

    @staticmethod
    def get_user_reports():
        """[MOD-05][BV-01-02] get_user_reports."""
        user_id = get_current_user_id()
        if not user_id:
            return jsonify({"error": "Vui long dang nhap."}), 401

        try:
            limit = min(max(int(request.args.get("limit", 50)), 1), 100)
            offset = max(int(request.args.get("offset", 0)), 0)
        except ValueError:
            return jsonify({"error": "limit hoac offset khong hop le."}), 400

        reports = ReportModel.get_user_reports(
            reporter_id=user_id,
            limit=limit,
            offset=offset,
        )
        return jsonify({"reports": reports, "total": len(reports)}), 200

    @staticmethod
    def get_report_detail(report_id: int):
        """[MOD-05][BV-01-02] get_report_detail."""
        user_id = get_current_user_id()
        if not user_id:
            return jsonify({"error": "Vui long dang nhap."}), 401

        detail = ReportModel.get_report_detail(
            reporter_id=user_id,
            report_id=report_id,
        )
        if not detail:
            return jsonify({"error": "Khong tim thay bao cao vi pham."}), 404

        return jsonify(detail), 200
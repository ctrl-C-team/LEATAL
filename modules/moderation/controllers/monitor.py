from flask import jsonify, request
from modules.moderation.models.monitor import ModerationMonitorModel
from modules.moderation.services import require_moderator


class ModerationMonitorController:
    """[MOD-06][KD-01-01] Xu ly nghiep vu giam sat tiep nhan bao cao va tu dong han che ghep tam thoi."""

    @staticmethod
    def _parse_optional_positive_int(raw_value, field_name: str, max_value: int | None = None):
        if raw_value is None:
            return None, None
        if isinstance(raw_value, str) and not raw_value.strip():
            return None, None
        try:
            val = int(raw_value)
        except (TypeError, ValueError):
            return None, (jsonify({"error": f"{field_name} phai la so nguyen hop le."}), 400)
        if val < 1:
            return None, (jsonify({"error": f"{field_name} phai lon hon hoac bang 1."}), 400)
        if max_value is not None and val > max_value:
            return None, (jsonify({"error": f"{field_name} khong duoc vuot qua {max_value}."}), 400)
        return val, None

    @staticmethod
    def get_monitoring_dashboard():
        """[MOD-06][KD-01-01] Lay bang giam sat tiep nhan bao cao, canh bao SLA 24h va tai khoan nguy co."""
        _, error_response = require_moderator()
        if error_response:
            return error_response

        window_hours, err = ModerationMonitorController._parse_optional_positive_int(
            request.args.get("window_hours"), "window_hours", max_value=720
        )
        if err:
            return err

        min_unique_reporters, err = ModerationMonitorController._parse_optional_positive_int(
            request.args.get("min_unique_reporters"), "min_unique_reporters", max_value=50
        )
        if err:
            return err

        urgent_min_reporters, err = ModerationMonitorController._parse_optional_positive_int(
            request.args.get("urgent_min_reporters"), "urgent_min_reporters", max_value=20
        )
        if err:
            return err

        try:
            limit = min(max(int(request.args.get("limit", 50)), 1), 100)
        except ValueError:
            return jsonify({"error": "limit khong hop le."}), 400

        result = ModerationMonitorModel.get_monitoring_dashboard(
            window_hours=window_hours,
            min_unique_reporters=min_unique_reporters,
            urgent_min_reporters=urgent_min_reporters,
            limit=limit,
        )
        return jsonify(result), 200

    @staticmethod
    def list_active_restrictions():
        """[MOD-06][KD-01-01] Tra cuu danh sach tai khoan dang bi Han che ghep con hieu luc."""
        _, error_response = require_moderator()
        if error_response:
            return error_response

        try:
            limit = min(max(int(request.args.get("limit", 50)), 1), 100)
            offset = max(int(request.args.get("offset", 0)), 0)
        except ValueError:
            return jsonify({"error": "limit hoac offset khong hop le."}), 400

        result = ModerationMonitorModel.list_active_restrictions(limit=limit, offset=offset)
        return jsonify(result), 200

    @staticmethod
    def evaluate_user_restriction(user_id: int):
        """[MOD-06][KD-01-01] Danh gia 1 tai khoan va tu dong ap dung Han che ghep tam thoi neu vuot nguong."""
        _, error_response = require_moderator()
        if error_response:
            return error_response

        data = request.get_json(silent=True) or {}

        trigger_report_id, err = ModerationMonitorController._parse_optional_positive_int(
            data.get("trigger_report_id", data.get("ma_bao_cao")), "trigger_report_id"
        )
        if err:
            return err

        window_hours, err = ModerationMonitorController._parse_optional_positive_int(
            data.get("window_hours"), "window_hours", max_value=720
        )
        if err:
            return err

        min_unique_reporters, err = ModerationMonitorController._parse_optional_positive_int(
            data.get("min_unique_reporters"), "min_unique_reporters", max_value=50
        )
        if err:
            return err

        urgent_min_reporters, err = ModerationMonitorController._parse_optional_positive_int(
            data.get("urgent_min_reporters"), "urgent_min_reporters", max_value=20
        )
        if err:
            return err

        restrict_hours, err = ModerationMonitorController._parse_optional_positive_int(
            data.get("restrict_hours"), "restrict_hours", max_value=720
        )
        if err:
            return err

        try:
            result = ModerationMonitorModel.evaluate_and_apply_match_restriction(
                target_user_id=user_id,
                trigger_report_id=trigger_report_id,
                window_hours=window_hours,
                min_unique_reporters=min_unique_reporters,
                urgent_min_reporters=urgent_min_reporters,
                restrict_hours=restrict_hours,
            )
        except LookupError as e:
            return jsonify({"error": str(e)}), 404
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        return jsonify(result), 200

    @staticmethod
    def scan_and_apply_restrictions():
        """[MOD-06][KD-01-01] Quet bao cao trong cua so thoi gian va tu dong han che ghep cac tai khoan vuot nguong."""
        _, error_response = require_moderator()
        if error_response:
            return error_response

        data = request.get_json(silent=True) or {}

        window_hours, err = ModerationMonitorController._parse_optional_positive_int(
            data.get("window_hours"), "window_hours", max_value=720
        )
        if err:
            return err

        min_unique_reporters, err = ModerationMonitorController._parse_optional_positive_int(
            data.get("min_unique_reporters"), "min_unique_reporters", max_value=50
        )
        if err:
            return err

        urgent_min_reporters, err = ModerationMonitorController._parse_optional_positive_int(
            data.get("urgent_min_reporters"), "urgent_min_reporters", max_value=20
        )
        if err:
            return err

        restrict_hours, err = ModerationMonitorController._parse_optional_positive_int(
            data.get("restrict_hours"), "restrict_hours", max_value=720
        )
        if err:
            return err

        limit, err = ModerationMonitorController._parse_optional_positive_int(
            data.get("limit", 100), "limit", max_value=500
        )
        if err:
            return err

        result = ModerationMonitorModel.scan_and_apply_match_restrictions(
            window_hours=window_hours,
            min_unique_reporters=min_unique_reporters,
            urgent_min_reporters=urgent_min_reporters,
            restrict_hours=restrict_hours,
            limit=limit or 100,
        )
        return jsonify(result), 200
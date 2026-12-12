from flask import jsonify, request
from modules.moderation.models.statistics import ModerationStatisticsModel
from modules.moderation.services import require_moderator


class ModerationStatisticsController:
    """[MOD-06][KD-07-01] Xu ly nghiep vu thong ke bao cao vi pham, ty le xu ly tu dong, tai pham va khieu nai."""

    @staticmethod
    def _parse_moderator_id(admin: dict):
        raw_mod = request.args.get(
            "moderator_id",
            request.args.get(
                "ma_nguoi_xu_ly",
                request.args.get("admin_id"),
            ),
        )
        if not isinstance(raw_mod, str) or not raw_mod.strip():
            return None, None

        val = raw_mod.strip().lower()
        if val == "me":
            return admin["ma_quan_tri_vien"], None

        try:
            return int(val), None
        except ValueError:
            return None, (jsonify({"error": "moderator_id / ma_nguoi_xu_ly khong hop le."}), 400)

    @staticmethod
    def get_overview_statistics():
        """[MOD-06][KD-07-01] Lay thong ke tong quan kiem duyet (bao cao, ty le tu dong, tai pham, khieu nai)."""
        admin, error_response = require_moderator()
        if error_response:
            return error_response

        date_from = request.args.get("date_from", request.args.get("tu_ngay"))
        date_to = request.args.get("date_to", request.args.get("den_ngay"))

        moderator_id, mod_err = ModerationStatisticsController._parse_moderator_id(admin)
        if mod_err:
            return mod_err

        try:
            stats = ModerationStatisticsModel.get_overview_statistics(
                date_from=date_from,
                date_to=date_to,
                moderator_id=moderator_id,
            )
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        return jsonify(stats), 200

    @staticmethod
    def get_repeat_offenders():
        """[MOD-06][KD-07-01] Tra cuu danh sach tai khoan tai pham co loc theo thoi gian va so lan vi pham."""
        _, error_response = require_moderator()
        if error_response:
            return error_response

        date_from = request.args.get("date_from", request.args.get("tu_ngay"))
        date_to = request.args.get("date_to", request.args.get("den_ngay"))

        raw_min = request.args.get(
            "min_violations",
            request.args.get("so_lan_toi_thieu", "2"),
        )
        try:
            min_violations = int(raw_min)
        except (TypeError, ValueError):
            return jsonify({"error": "min_violations / so_lan_toi_thieu khong hop le."}), 400

        try:
            limit = min(max(int(request.args.get("limit", 50)), 1), 100)
            offset = max(int(request.args.get("offset", 0)), 0)
        except ValueError:
            return jsonify({"error": "limit hoac offset khong hop le."}), 400

        try:
            result = ModerationStatisticsModel.get_repeat_offenders(
                date_from=date_from,
                date_to=date_to,
                min_violations=min_violations,
                limit=limit,
                offset=offset,
            )
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        return jsonify(result), 200
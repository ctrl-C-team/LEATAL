from flask import jsonify, request
from modules.support_desk.models.statistics import SupportStatisticsModel
from modules.support_desk.services import require_support_agent


class SupportStatisticsController:
    """[MOD-08][HT-03-01] Xu ly nghiep vu tra cuu lich su va thong ke xu ly phieu ho tro."""

    @staticmethod
    def _parse_assigned_admin(admin: dict):
        raw_assigned = request.args.get(
            "assigned_to",
            request.args.get(
                "assigned_admin_id",
                request.args.get("ma_quan_tri_vien_phu_trach"),
            ),
        )
        if not isinstance(raw_assigned, str) or not raw_assigned.strip():
            return None, None

        val = raw_assigned.strip().lower()
        if val == "me":
            return admin["ma_quan_tri_vien"], None

        try:
            return int(val), None
        except ValueError:
            return None, (jsonify({"error": "assigned_to / assigned_admin_id khong hop le."}), 400)

    @staticmethod
    def get_overview_statistics():
        """[MOD-08][HT-03-01] Lay thong ke tong quan, theo phan loai, theo nhan vien va xu huong theo ngay."""
        admin, error_response = require_support_agent()
        if error_response:
            return error_response

        date_from = request.args.get("date_from", request.args.get("tu_ngay"))
        date_to = request.args.get("date_to", request.args.get("den_ngay"))

        assigned_admin_id, assigned_err = SupportStatisticsController._parse_assigned_admin(admin)
        if assigned_err:
            return assigned_err

        try:
            stats = SupportStatisticsModel.get_overview_statistics(
                date_from=date_from,
                date_to=date_to,
                assigned_admin_id=assigned_admin_id,
            )
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        return jsonify(stats), 200

    @staticmethod
    def get_ticket_history():
        """[MOD-08][HT-03-01] Tra cuu lich su xu ly phieu ho tro co loc va phan trang."""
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

        assigned_admin_id, assigned_err = SupportStatisticsController._parse_assigned_admin(admin)
        if assigned_err:
            return assigned_err

        user_id = None
        raw_user_id = request.args.get("user_id", request.args.get("ma_nguoi_dung"))
        if isinstance(raw_user_id, str) and raw_user_id.strip():
            try:
                user_id = int(raw_user_id.strip())
            except ValueError:
                return jsonify({"error": "user_id / ma_nguoi_dung khong hop le."}), 400

        date_from = request.args.get("date_from", request.args.get("tu_ngay"))
        date_to = request.args.get("date_to", request.args.get("den_ngay"))

        raw_keyword = request.args.get("keyword", request.args.get("q"))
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
            result = SupportStatisticsModel.get_ticket_history(
                status=status,
                category=category,
                assigned_admin_id=assigned_admin_id,
                user_id=user_id,
                date_from=date_from,
                date_to=date_to,
                keyword=keyword,
                limit=limit,
                offset=offset,
            )
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        return jsonify(result), 200
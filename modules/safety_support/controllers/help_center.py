from flask import jsonify, request
from modules.safety_support.models.help_center import HelpCenterModel


class HelpCenterController:
    """[MOD-05][BV-05-01] Xu ly nghiep vu cho BV-05: Trung tam huong dan (FAQ) va dieu khoan/chinh sach."""

    @staticmethod
    def get_categories():
        """[MOD-05][BV-05-01] get_categories."""
        categories = HelpCenterModel.get_categories()
        return jsonify({"categories": categories, "total": len(categories)}), 200

    @staticmethod
    def get_guides():
        """[MOD-05][BV-05-01] get_guides."""
        raw_category = request.args.get("category", request.args.get("ma_danh_muc"))
        category_code = (
            raw_category.strip()
            if isinstance(raw_category, str) and raw_category.strip()
            else None
        )

        raw_keyword = request.args.get(
            "q",
            request.args.get("keyword", request.args.get("tu_khoa")),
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

        guides = HelpCenterModel.get_guides(
            category_code=category_code,
            keyword=keyword,
            limit=limit,
            offset=offset,
        )
        return jsonify({"guides": guides, "total": len(guides)}), 200

    @staticmethod
    def get_guide_detail(guide_id: int):
        """[MOD-05][BV-05-01] get_guide_detail."""
        guide = HelpCenterModel.get_guide_detail(guide_id=guide_id)
        if not guide:
            return jsonify({"error": "Khong tim thay bai huong dan."}), 404

        return jsonify({"guide": guide}), 200

    @staticmethod
    def get_policies():
        """[MOD-05][BV-05-01] get_policies."""
        raw_type = request.args.get("type", request.args.get("loai_van_ban"))
        policy_type = (
            raw_type.strip()
            if isinstance(raw_type, str) and raw_type.strip()
            else None
        )

        try:
            policies = HelpCenterModel.get_active_policies(policy_type=policy_type)
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        return jsonify({"policies": policies, "total": len(policies)}), 200

    @staticmethod
    def get_policy_detail(policy_id: int):
        """[MOD-05][BV-05-01] get_policy_detail."""
        policy = HelpCenterModel.get_policy_detail(policy_id=policy_id)
        if not policy:
            return jsonify({"error": "Khong tim thay van ban chinh sach."}), 404

        return jsonify({"policy": policy}), 200
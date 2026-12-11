from flask import jsonify, request
from modules.support_desk.models.help_center import SupportHelpCenterModel
from modules.support_desk.services import require_support_agent


class SupportHelpCenterController:
    """[MOD-08][HT-04-01] Xu ly nghiep vu: Quan tri danh muc huong dan va bai viet FAQ."""

    # =========================================================================
    # DANH MUC HUONG DAN (danh_muc_huong_dan)
    # =========================================================================

    @staticmethod
    def get_categories():
        _, error_response = require_support_agent()
        if error_response:
            return error_response

        categories = SupportHelpCenterModel.get_categories()
        return jsonify({"categories": categories, "total": len(categories)}), 200

    @staticmethod
    def create_category():
        _, error_response = require_support_agent()
        if error_response:
            return error_response

        raw_data = request.get_json(silent=True)
        data = raw_data if isinstance(raw_data, dict) else {}

        category_code = data.get("category_code", data.get("ma_danh_muc"))
        if not isinstance(category_code, str) or not category_code.strip():
            return jsonify({"error": "Thieu ma danh muc (ma_danh_muc)."}), 400

        name = data.get("name", data.get("ten_danh_muc"))
        if not isinstance(name, str) or not name.strip():
            return jsonify({"error": "Thieu ten danh muc (ten_danh_muc)."}), 400

        sort_order = data.get("sort_order", data.get("thu_tu", 10))

        try:
            created = SupportHelpCenterModel.create_category(
                category_code=category_code,
                name=name,
                sort_order=sort_order,
            )
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        return jsonify({"message": "Da tao danh muc huong dan.", "category": created}), 201

    @staticmethod
    def update_category(category_code: str):
        _, error_response = require_support_agent()
        if error_response:
            return error_response

        raw_data = request.get_json(silent=True)
        data = raw_data if isinstance(raw_data, dict) else {}

        name = None
        if "name" in data or "ten_danh_muc" in data:
            raw_name = data.get("name", data.get("ten_danh_muc"))
            if not isinstance(raw_name, str):
                return jsonify({"error": "ten_danh_muc phai la chuoi ky tu."}), 400
            name = raw_name

        sort_order = None
        if "sort_order" in data or "thu_tu" in data:
            sort_order = data.get("sort_order", data.get("thu_tu"))

        try:
            updated = SupportHelpCenterModel.update_category(
                category_code=category_code,
                name=name,
                sort_order=sort_order,
            )
        except LookupError as e:
            return jsonify({"error": str(e)}), 404
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        return jsonify({"message": "Da cap nhat danh muc huong dan.", "category": updated}), 200

    @staticmethod
    def delete_category(category_code: str):
        _, error_response = require_support_agent()
        if error_response:
            return error_response

        try:
            deleted = SupportHelpCenterModel.delete_category(category_code=category_code)
        except LookupError as e:
            return jsonify({"error": str(e)}), 404
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        return jsonify({"message": "Da xoa danh muc huong dan.", "category": deleted}), 200

    # =========================================================================
    # BAI VIET HUONG DAN / FAQ (huong_dan)
    # =========================================================================

    @staticmethod
    def get_articles():
        _, error_response = require_support_agent()
        if error_response:
            return error_response

        raw_category = request.args.get("category_code", request.args.get("ma_danh_muc"))
        category_code = (
            raw_category.strip()
            if isinstance(raw_category, str) and raw_category.strip()
            else None
        )

        raw_status = request.args.get("status", request.args.get("trang_thai"))
        status = (
            raw_status.strip()
            if isinstance(raw_status, str) and raw_status.strip()
            else None
        )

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
            articles = SupportHelpCenterModel.get_articles(
                category_code=category_code,
                status=status,
                keyword=keyword,
                limit=limit,
                offset=offset,
            )
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        return jsonify({"articles": articles, "total": len(articles)}), 200

    @staticmethod
    def get_article_detail(article_id: int):
        _, error_response = require_support_agent()
        if error_response:
            return error_response

        article = SupportHelpCenterModel.get_article_detail(article_id=article_id)
        if not article:
            return jsonify({"error": "Khong tim thay bai viet huong dan."}), 404

        return jsonify({"article": article}), 200

    @staticmethod
    def create_article():
        admin, error_response = require_support_agent()
        if error_response:
            return error_response

        raw_data = request.get_json(silent=True)
        data = raw_data if isinstance(raw_data, dict) else {}

        category_code = data.get("category_code", data.get("ma_danh_muc"))
        if not isinstance(category_code, str) or not category_code.strip():
            return jsonify({"error": "Thieu ma danh muc (ma_danh_muc)."}), 400

        question = data.get("question", data.get("cau_hoi"))
        if not isinstance(question, str) or not question.strip():
            return jsonify({"error": "Thieu cau hoi / tieu de bai viet (cau_hoi)."}), 400

        answer = data.get("answer", data.get("noi_dung_tra_loi"))
        if not isinstance(answer, str) or not answer.strip():
            return jsonify({"error": "Thieu noi dung tra loi (noi_dung_tra_loi)."}), 400

        sort_order = data.get("sort_order", data.get("thu_tu_hien_thi", 0))

        raw_status = data.get("status", data.get("trang_thai"))
        if raw_status is None:
            status = "Hiện"
        elif isinstance(raw_status, str):
            status = raw_status.strip() or "Hiện"
        else:
            return jsonify({"error": "trang_thai phai la 'Ẩn' hoac 'Hiện'."}), 400

        try:
            created = SupportHelpCenterModel.create_article(
                category_code=category_code,
                question=question,
                answer=answer,
                admin_id=admin["ma_quan_tri_vien"],
                sort_order=sort_order,
                status=status,
            )
        except LookupError as e:
            return jsonify({"error": str(e)}), 404
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        return jsonify({"message": "Da tao bai viet huong dan.", "article": created}), 201

    @staticmethod
    def update_article(article_id: int):
        admin, error_response = require_support_agent()
        if error_response:
            return error_response

        raw_data = request.get_json(silent=True)
        data = raw_data if isinstance(raw_data, dict) else {}

        category_code = None
        if "category_code" in data or "ma_danh_muc" in data:
            raw_code = data.get("category_code", data.get("ma_danh_muc"))
            if not isinstance(raw_code, str):
                return jsonify({"error": "ma_danh_muc phai la chuoi ky tu."}), 400
            category_code = raw_code

        question = None
        if "question" in data or "cau_hoi" in data:
            raw_question = data.get("question", data.get("cau_hoi"))
            if not isinstance(raw_question, str):
                return jsonify({"error": "cau_hoi phai la chuoi ky tu."}), 400
            question = raw_question

        answer = None
        if "answer" in data or "noi_dung_tra_loi" in data:
            raw_answer = data.get("answer", data.get("noi_dung_tra_loi"))
            if not isinstance(raw_answer, str):
                return jsonify({"error": "noi_dung_tra_loi phai la chuoi ky tu."}), 400
            answer = raw_answer

        sort_order = None
        if "sort_order" in data or "thu_tu_hien_thi" in data:
            sort_order = data.get("sort_order", data.get("thu_tu_hien_thi"))

        status = None
        if "status" in data or "trang_thai" in data:
            raw_status = data.get("status", data.get("trang_thai"))
            if not isinstance(raw_status, str):
                return jsonify({"error": "trang_thai phai la 'Ẩn' hoac 'Hiện'."}), 400
            status = raw_status.strip()

        try:
            updated = SupportHelpCenterModel.update_article(
                article_id=article_id,
                admin_id=admin["ma_quan_tri_vien"],
                category_code=category_code,
                question=question,
                answer=answer,
                sort_order=sort_order,
                status=status,
            )
        except LookupError as e:
            return jsonify({"error": str(e)}), 404
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

        return jsonify({"message": "Da cap nhat bai viet huong dan.", "article": updated}), 200

    @staticmethod
    def delete_article(article_id: int):
        _, error_response = require_support_agent()
        if error_response:
            return error_response

        try:
            deleted = SupportHelpCenterModel.delete_article(article_id=article_id)
        except LookupError as e:
            return jsonify({"error": str(e)}), 404

        return jsonify({"message": "Da xoa bai viet huong dan.", "article": deleted}), 200
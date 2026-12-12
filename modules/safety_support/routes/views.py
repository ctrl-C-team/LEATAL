from flask import current_app, render_template, session
from .. import safety_support_bp


def _view_context(active_page: str) -> dict:
    return {
        "active_page": active_page,
        "session_user_id": session.get("ma_nguoi_dung") or session.get("user_id"),
        "is_debug": current_app.debug,
    }


@safety_support_bp.route("/", methods=["GET"])
def dashboard_page():
    '''[MOD-05][BV-01-01..BV-05-01] Trang tong quan trung tam an toan va ho tro nguoi dung.'''
    return render_template("safety_support/index.html", **_view_context("dashboard"))


@safety_support_bp.route("/reports", methods=["GET"])
def reports_page():
    '''[MOD-05][BV-01-01][BV-01-02] Giao dien gui bao cao vi pham va theo doi trang thai xu ly.'''
    return render_template("safety_support/reports.html", **_view_context("reports"))


@safety_support_bp.route("/blocks", methods=["GET"])
def blocks_page():
    '''[MOD-05][BV-02-01] Giao dien quan ly danh sach chan va bo chan nguoi dung.'''
    return render_template("safety_support/blocks.html", **_view_context("blocks"))


@safety_support_bp.route("/notifications", methods=["GET"])
def notifications_page():
    '''[MOD-05][BV-03-01] Giao dien trung tam thong bao va cau hinh bat tat nhom thong bao.'''
    return render_template("safety_support/notifications.html", **_view_context("notifications"))


@safety_support_bp.route("/support", methods=["GET"])
def support_page():
    '''[MOD-05][BV-04-01] Giao dien gui phieu ho tro ky thuat va khieu nai che tai.'''
    return render_template("safety_support/support.html", **_view_context("support"))


@safety_support_bp.route("/help-center", methods=["GET"])
def help_center_page():
    '''[MOD-05][BV-05-01] Giao dien tra cuu huong dan su dung, FAQ va van ban chinh sach.'''
    return render_template("safety_support/help_center.html", **_view_context("help_center"))

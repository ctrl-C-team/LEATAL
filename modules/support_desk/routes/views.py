from flask import current_app, render_template, session
from .. import support_desk_bp


def _view_context(active_page: str) -> dict:
    return {
        "active_page": active_page,
        "session_admin_id": session.get("ma_quan_tri_vien") or session.get("admin_id"),
        "admin_name": session.get("admin_ten"),
        "is_super_admin": bool(session.get("la_super_admin")),
        "is_debug": current_app.debug,
    }


@support_desk_bp.route("/", methods=["GET"])
def dashboard_page():
    '''[MOD-08][HT-01-01][HT-03-01] Giao dien tong quan, canh bao phan hoi moi, thong ke va lich su ho tro.'''
    return render_template("support_desk/index.html", **_view_context("dashboard"))


@support_desk_bp.route("/tickets", methods=["GET"])
def tickets_page():
    '''[MOD-08][HT-01-01][HT-02-01] Giao dien hang doi phieu ho tro, trao doi phan hoi va chuyen kiem duyet.'''
    return render_template("support_desk/tickets.html", **_view_context("tickets"))


@support_desk_bp.route("/help-center", methods=["GET"])
def help_center_page():
    '''[MOD-08][HT-04-01] Giao dien quan tri danh muc va bai viet trung tam huong dan FAQ.'''
    return render_template("support_desk/help_center.html", **_view_context("help_center"))

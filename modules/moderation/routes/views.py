from flask import current_app, render_template, session
from .. import moderation_bp


def _view_context(active_page: str) -> dict:
    return {
        "active_page": active_page,
        "session_admin_id": session.get("ma_quan_tri_vien") or session.get("admin_id"),
        "admin_name": session.get("admin_ten"),
        "is_super_admin": bool(session.get("la_super_admin")),
        "is_debug": current_app.debug,
    }


@moderation_bp.route("/", methods=["GET"])
def dashboard_page():
    '''[MOD-06][KD-01-01][KD-07-01] Giao dien giam sat bao cao 24h, tu dong han che ghep va thong ke kiem duyet.'''
    return render_template("moderation/index.html", **_view_context("dashboard"))


@moderation_bp.route("/reports", methods=["GET"])
def reports_page():
    '''[MOD-06][KD-02-01][KD-03-01][KD-04-01] Giao dien hang doi bao cao, xem bang chung SHA-256, do tin cay va xu ly.'''
    return render_template("moderation/reports.html", **_view_context("reports"))


@moderation_bp.route("/sanctions", methods=["GET"])
def sanctions_page():
    '''[MOD-06][KD-04-01][KD-04-02][KD-06-01] Giao dien nhat ky che tai, duyet khoa vinh vien 2 nguoi va mo khoa het han.'''
    return render_template("moderation/sanctions.html", **_view_context("sanctions"))


@moderation_bp.route("/appeals", methods=["GET"])
def appeals_page():
    '''[MOD-06][KD-05-01] Giao dien tiep nhan va xet duyet khieu nai che tai doc lap.'''
    return render_template("moderation/appeals.html", **_view_context("appeals"))

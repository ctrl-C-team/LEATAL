from modules.safety_support import safety_support_bp
from modules.safety_support.controllers.report import ReportController


@safety_support_bp.route("/api/reports/reasons", methods=["GET"])
def api_get_report_reasons():
    """[MOD-05][BV-01-01] Lay danh sach ly do bao cao dang hien thi."""
    return ReportController.get_reasons()


@safety_support_bp.route("/api/reports", methods=["POST"])
def api_create_report():
    """[MOD-05][BV-01-01] Gui bao cao vi pham (khong ngat phien goi, luu bang chung kem SHA-256)."""
    return ReportController.create_report()


@safety_support_bp.route("/api/reports", methods=["GET"])
def api_get_user_reports():
    """[MOD-05][BV-01-02] Lay lich su bao cao vi pham do nguoi dung da gui."""
    return ReportController.get_user_reports()


@safety_support_bp.route("/api/reports/<int:report_id>", methods=["GET"])
def api_get_report_detail(report_id: int):
    """[MOD-05][BV-01-02] Xem chi tiet 1 bao cao vi pham va bang chung kem theo."""
    return ReportController.get_report_detail(report_id)
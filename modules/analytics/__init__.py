"""System Analytics module (TKE-01-01 to TKE-04-01) for Analyst & Super Admin."""

from .routes import analytics_bp


def init_analytics(app):
    """Register the analytics blueprint."""
    if analytics_bp.name not in app.blueprints:
        app.register_blueprint(analytics_bp)


__all__ = ["analytics_bp", "init_analytics"]

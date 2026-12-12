"""Matching & Social module (KN-01-01 to KN-05-01)."""

from .routes import matching_social_bp
from .socket_events import register_matching_socketio


def init_matching_social(app, socketio=None):
    """Register the matching_social blueprint and optional SocketIO handlers."""
    if matching_social_bp.name not in app.blueprints:
        app.register_blueprint(matching_social_bp)
    if socketio is not None:
        register_matching_socketio(socketio)


__all__ = ["matching_social_bp", "init_matching_social", "register_matching_socketio"]

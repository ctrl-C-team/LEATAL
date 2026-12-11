"""Live Call module (TT-01-01 to TT-03-03): WebRTC rooms, direct friend calls, temp chat."""

from .routes import live_call_bp
from .socket_events import register_live_call_socketio


def init_live_call(app, socketio=None):
    """Register the live_call blueprint and optional SocketIO handlers."""
    if live_call_bp.name not in app.blueprints:
        app.register_blueprint(live_call_bp)
    if socketio is not None:
        register_live_call_socketio(socketio)


__all__ = ["live_call_bp", "init_live_call", "register_live_call_socketio"]

"""Flask-SocketIO real-time event handlers for matching & 1-1 friend chat."""

from __future__ import annotations

from flask import session
from flask_socketio import SocketIO, join_room, leave_room

from .models import ChatModel
from .services import presence_service


def _session_user_id() -> int | None:
    raw = session.get("user_id") or session.get("ma_nguoi_dung")
    try:
        return int(raw) if raw is not None else None
    except (TypeError, ValueError):
        return None


def register_matching_socketio(socketio: SocketIO) -> None:
    """Attach SocketIO listeners for matching notifications and friend chat."""

    @socketio.on("connect")
    def handle_connect():
        user_id = _session_user_id()
        if user_id:
            presence_service.socket_connected(user_id)
            join_room(f"user_{user_id}")

    @socketio.on("disconnect")
    def handle_disconnect():
        user_id = _session_user_id()
        if user_id:
            presence_service.socket_disconnected(user_id)

    @socketio.on("join_conversation")
    def handle_join_conversation(data):
        user_id = _session_user_id()
        conv_id = (data or {}).get("conversation_id")
        if not user_id or not conv_id:
            return
        if ChatModel.get_conversation_partner(int(conv_id), user_id):
            join_room(f"conv_{int(conv_id)}")

    @socketio.on("leave_conversation")
    def handle_leave_conversation(data):
        conv_id = (data or {}).get("conversation_id")
        if conv_id:
            leave_room(f"conv_{int(conv_id)}")

    @socketio.on("typing_in_conversation")
    def handle_typing(data):
        user_id = _session_user_id()
        conv_id = (data or {}).get("conversation_id")
        if not user_id or not conv_id:
            return
        if ChatModel.get_conversation_partner(int(conv_id), user_id):
            socketio.emit(
                "partner_typing",
                {"conversation_id": int(conv_id), "user_id": user_id},
                to=f"conv_{int(conv_id)}",
                include_self=False,
            )

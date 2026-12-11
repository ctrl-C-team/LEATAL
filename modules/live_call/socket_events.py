"""Flask-SocketIO signaling & real-time events for modules/live_call (TT-01-01 to TT-03-03)."""

from __future__ import annotations

from flask import session
from flask_socketio import SocketIO, join_room, leave_room

from .models import LiveCallSessionModel
from .services import call_runtime, temp_chat_buffer


def _session_user_id() -> int | None:
    raw = session.get("user_id") or session.get("ma_nguoi_dung")
    try:
        return int(raw) if raw is not None else None
    except (TypeError, ValueError):
        return None


def register_live_call_socketio(socketio: SocketIO) -> None:
    """Attach SocketIO listeners for WebRTC signaling, media toggles, and in-call chat."""

    @socketio.on("connect")
    def handle_live_call_connect():
        user_id = _session_user_id()
        if user_id:
            join_room(f"user_{user_id}")

    @socketio.on("disconnect")
    def handle_live_call_disconnect():
        user_id = _session_user_id()
        if not user_id:
            return
        for ma_phien in call_runtime.get_rooms_for_user(user_id):
            info = call_runtime.user_disconnected(ma_phien, user_id)
            if info.get("tracked"):
                socketio.emit(
                    "partner_reconnecting",
                    {
                        "ma_phien": ma_phien,
                        "user_id": user_id,
                        "timeout_seconds": info["timeout_seconds"],
                    },
                    to=f"call_{ma_phien}",
                    include_self=False,
                )

    @socketio.on("join_call_room")
    def handle_join_call_room(data):
        user_id = _session_user_id()
        ma_phien = (data or {}).get("ma_phien")
        if not user_id or not ma_phien:
            return
        ma_phien = int(ma_phien)
        if not LiveCallSessionModel.is_participant(ma_phien, user_id):
            return

        join_room(f"call_{ma_phien}")
        sess = LiveCallSessionModel.get_session(ma_phien, viewer_id=user_id)
        loai_phien = sess["loai_phien"] if sess else "Ghép cặp"
        state = call_runtime.user_joined(ma_phien, user_id, loai_phien=loai_phien)

        if state["both_connected"]:
            LiveCallSessionModel.mark_connected(ma_phien, user_id)

        socketio.emit(
            "call_peer_joined",
            {
                "ma_phien": ma_phien,
                "user_id": user_id,
                "reconnected": state["reconnected"],
                "both_connected": state["both_connected"],
                "connected_users": state["connected_users"],
            },
            to=f"call_{ma_phien}",
        )

    @socketio.on("leave_call_room")
    def handle_leave_call_room(data):
        ma_phien = (data or {}).get("ma_phien")
        if ma_phien:
            leave_room(f"call_{int(ma_phien)}")

    @socketio.on("webrtc_offer")
    def handle_webrtc_offer(data):
        user_id = _session_user_id()
        ma_phien = (data or {}).get("ma_phien")
        sdp = (data or {}).get("sdp")
        if not user_id or not ma_phien or not sdp:
            return
        ma_phien = int(ma_phien)
        if not LiveCallSessionModel.is_participant(ma_phien, user_id):
            return
        socketio.emit(
            "webrtc_offer",
            {"ma_phien": ma_phien, "from_user_id": user_id, "sdp": sdp},
            to=f"call_{ma_phien}",
            include_self=False,
        )

    @socketio.on("webrtc_answer")
    def handle_webrtc_answer(data):
        user_id = _session_user_id()
        ma_phien = (data or {}).get("ma_phien")
        sdp = (data or {}).get("sdp")
        if not user_id or not ma_phien or not sdp:
            return
        ma_phien = int(ma_phien)
        if not LiveCallSessionModel.is_participant(ma_phien, user_id):
            return
        socketio.emit(
            "webrtc_answer",
            {"ma_phien": ma_phien, "from_user_id": user_id, "sdp": sdp},
            to=f"call_{ma_phien}",
            include_self=False,
        )

    @socketio.on("webrtc_ice_candidate")
    def handle_webrtc_ice(data):
        user_id = _session_user_id()
        ma_phien = (data or {}).get("ma_phien")
        candidate = (data or {}).get("candidate")
        if not user_id or not ma_phien or not candidate:
            return
        ma_phien = int(ma_phien)
        if not LiveCallSessionModel.is_participant(ma_phien, user_id):
            return
        socketio.emit(
            "webrtc_ice_candidate",
            {"ma_phien": ma_phien, "from_user_id": user_id, "candidate": candidate},
            to=f"call_{ma_phien}",
            include_self=False,
        )

    @socketio.on("call_media_state")
    def handle_media_state(data):
        user_id = _session_user_id()
        ma_phien = (data or {}).get("ma_phien")
        if not user_id or not ma_phien:
            return
        ma_phien = int(ma_phien)
        if not LiveCallSessionModel.is_participant(ma_phien, user_id):
            return
        socketio.emit(
            "partner_media_state",
            {
                "ma_phien": ma_phien,
                "user_id": user_id,
                "mic_on": bool((data or {}).get("mic_on", True)),
                "cam_on": bool((data or {}).get("cam_on", True)),
                "bg_filter": str((data or {}).get("bg_filter", "none")),
                "screen_sharing": bool((data or {}).get("screen_sharing", False)),
            },
            to=f"call_{ma_phien}",
            include_self=False,
        )

    @socketio.on("call_chat_send")
    def handle_call_chat_send(data):
        user_id = _session_user_id()
        ma_phien = (data or {}).get("ma_phien")
        content = (data or {}).get("content", "")
        if not user_id or not ma_phien:
            return
        ma_phien = int(ma_phien)
        if not LiveCallSessionModel.is_participant(ma_phien, user_id):
            return
        user = LiveCallSessionModel.get_user_basic(user_id)
        sender_name = (user or {}).get("ten_hien_thi") or f"Người học #{user_id}"
        try:
            msg = temp_chat_buffer.add_message(ma_phien, user_id, sender_name, content)
        except ValueError:
            return
        socketio.emit("call_chat_message", msg, to=f"call_{ma_phien}")

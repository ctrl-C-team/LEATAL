"""Flask routes & REST APIs for modules/live_call (TT-01-01 to TT-03-03)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from functools import wraps
from typing import Any, Callable, Optional

from flask import (
    Blueprint,
    current_app,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from .models import LiveCallSessionModel
from .services import (
    ALLOWED_BG_FILTERS,
    POST_CALL_CARD_SECONDS,
    call_runtime,
    temp_chat_buffer,
)


live_call_bp = Blueprint(
    "live_call",
    __name__,
    url_prefix="/call",
    template_folder="templates",
    static_folder="static",
)


def get_current_user_id() -> Optional[int]:
    raw = session.get("user_id") or session.get("ma_nguoi_dung")
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _api_login_required(fn: Callable) -> Callable:
    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any):
        user_id = get_current_user_id()
        if not user_id:
            return jsonify({"ok": False, "error": "Vui lòng đăng nhập để sử dụng phòng gọi."}), 401
        return fn(user_id, *args, **kwargs)

    return wrapper


def _page_login_required(fn: Callable) -> Callable:
    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any):
        user_id = get_current_user_id()
        if not user_id:
            if current_app.config.get("LIVE_CALL_DEV_MODE"):
                return redirect(url_for("live_call.dev_switch_page"))
            if "auth.login" in current_app.view_functions:
                return redirect(url_for("auth.login"))
            return redirect("/login")
        return fn(user_id, *args, **kwargs)

    return wrapper


def _make_json_safe(obj: Any) -> Any:
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, dict):
        return {k: _make_json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_make_json_safe(v) for v in obj]
    return obj


def _emit_socket_event(event: str, payload: dict[str, Any], room: str) -> None:
    socketio = current_app.extensions.get("socketio")
    if socketio:
        socketio.emit(event, _make_json_safe(payload), to=room)


# ---------------------------------------------------------------------------
# Web Pages
# ---------------------------------------------------------------------------


@live_call_bp.route("/")
@_page_login_required
def lobby_page(user_id: int):
    current_user = LiveCallSessionModel.get_user_basic(user_id)
    friends = LiveCallSessionModel.list_friends_for_call(user_id)
    recent_sessions = LiveCallSessionModel.list_recent_sessions(user_id, limit=10)
    ring_timeout = call_runtime.get_ring_timeout()
    return render_template(
        "live_call/lobby.html",
        current_user=current_user,
        friends=friends,
        recent_sessions=recent_sessions,
        ring_timeout=ring_timeout,
        dev_mode=bool(current_app.config.get("LIVE_CALL_DEV_MODE")),
    )


@live_call_bp.route("/<int:ma_phien>")
@_page_login_required
def room_page(user_id: int, ma_phien: int):
    current_user = LiveCallSessionModel.get_user_basic(user_id)
    sess = LiveCallSessionModel.get_session(ma_phien, viewer_id=user_id)
    if not sess or not sess.get("viewer_participant"):
        return render_template(
            "live_call/lobby.html",
            current_user=current_user,
            friends=LiveCallSessionModel.list_friends_for_call(user_id),
            recent_sessions=LiveCallSessionModel.list_recent_sessions(user_id, limit=10),
            ring_timeout=call_runtime.get_ring_timeout(),
            error_message="Không tìm thấy phiên gọi hoặc bạn không thuộc phiên này.",
            dev_mode=bool(current_app.config.get("LIVE_CALL_DEV_MODE")),
        ), 404

    icebreakers = LiveCallSessionModel.get_icebreakers(sess.get("ma_chu_de"), limit=5)
    temp_messages = temp_chat_buffer.get_messages(ma_phien)
    return render_template(
        "live_call/room.html",
        current_user=current_user,
        session_info=sess,
        icebreakers=icebreakers,
        temp_messages=temp_messages,
        reconnect_timeout=call_runtime.get_reconnect_timeout(),
        ring_timeout=call_runtime.get_ring_timeout(),
        post_call_seconds=POST_CALL_CARD_SECONDS,
        can_next=(sess["loai_phien"] == "Ghép cặp"),
        dev_mode=bool(current_app.config.get("LIVE_CALL_DEV_MODE")),
    )


@live_call_bp.route("/dev-switch", methods=["GET", "POST"])
def dev_switch_page():
    if not current_app.config.get("LIVE_CALL_DEV_MODE"):
        return jsonify({"ok": False, "error": "Dev mode is disabled."}), 403
    if request.method == "POST":
        uid = request.form.get("user_id")
        if uid:
            session["user_id"] = int(uid)
            return redirect(url_for("live_call.lobby_page"))
    db_error = None
    users: list[dict[str, Any]] = []
    try:
        users = LiveCallSessionModel.list_dev_users()
    except Exception as exc:
        db_error = str(exc)
    return render_template(
        "live_call/dev_switch.html",
        users=users,
        db_error=db_error,
        current_user_id=get_current_user_id(),
        dev_mode=True,
    )


# ---------------------------------------------------------------------------
# REST APIs — Live Call Session (TT-01-01 .. TT-01-04, TT-03-01 .. TT-03-03)
# ---------------------------------------------------------------------------


@live_call_bp.route("/api/sessions/<int:ma_phien>", methods=["GET"])
@_api_login_required
def api_get_session(user_id: int, ma_phien: int):
    sess = LiveCallSessionModel.get_session(ma_phien, viewer_id=user_id)
    if not sess or not sess.get("viewer_participant"):
        return jsonify({"ok": False, "error": "Không tìm thấy phiên gọi."}), 404
    icebreakers = LiveCallSessionModel.get_icebreakers(sess.get("ma_chu_de"), limit=5)
    return jsonify(
        _make_json_safe(
            {
                "ok": True,
                "session": sess,
                "icebreakers": icebreakers,
                "can_next": sess["loai_phien"] == "Ghép cặp",
                "reconnect_timeout": call_runtime.get_reconnect_timeout(),
                "post_call_seconds": POST_CALL_CARD_SECONDS,
            }
        )
    )


@live_call_bp.route("/api/sessions/<int:ma_phien>/connect", methods=["POST"])
@_api_login_required
def api_connect_session(user_id: int, ma_phien: int):
    if not LiveCallSessionModel.is_participant(ma_phien, user_id):
        return jsonify({"ok": False, "error": "Bạn không thuộc phiên gọi này."}), 403
    updated = LiveCallSessionModel.mark_connected(ma_phien, user_id)
    if not updated:
        return jsonify({"ok": False, "error": "Không tìm thấy phiên gọi."}), 404
    return jsonify(_make_json_safe({"ok": True, "session": updated}))


@live_call_bp.route("/api/sessions/<int:ma_phien>/next", methods=["POST"])
@_api_login_required
def api_next_partner(user_id: int, ma_phien: int):
    """TT-01-03: Switch partner (Next) with 60s post-call card. Only allowed for matched calls."""
    sess = LiveCallSessionModel.get_session(ma_phien, viewer_id=user_id)
    if not sess or not sess.get("viewer_participant"):
        return jsonify({"ok": False, "error": "Bạn không thuộc phiên gọi này."}), 403
    if sess["loai_phien"] != "Ghép cặp":
        return jsonify({"ok": False, "error": "Cuộc gọi trực tiếp bạn bè không hỗ trợ nút Next."}), 400

    updated = LiveCallSessionModel.finish_session(ma_phien, user_id, "Next")
    call_runtime.clear_room(ma_phien)
    _emit_socket_event(
        "call_ended",
        {
            "ma_phien": ma_phien,
            "ly_do_ket_thuc": "Next",
            "actor_id": user_id,
            "auto_rematch": True,
            "post_call_seconds": POST_CALL_CARD_SECONDS,
        },
        room=f"call_{ma_phien}",
    )
    return jsonify(
        _make_json_safe(
            {
                "ok": True,
                "session": updated,
                "post_call_seconds": POST_CALL_CARD_SECONDS,
                "rematch_url": "/matching/",
            }
        )
    )


@live_call_bp.route("/api/sessions/<int:ma_phien>/end", methods=["POST"])
@_api_login_required
def api_end_call(user_id: int, ma_phien: int):
    """TT-03-03 / TT-01-04: End a call cleanly or due to reconnect timeout."""
    if not LiveCallSessionModel.is_participant(ma_phien, user_id):
        return jsonify({"ok": False, "error": "Bạn không thuộc phiên gọi này."}), 403

    payload = request.get_json(silent=True) or {}
    reason = payload.get("ly_do_ket_thuc", "Kết thúc chủ động")
    if reason not in ("Kết thúc chủ động", "Mất kết nối", "Chặn"):
        return jsonify({"ok": False, "error": "Lý do kết thúc không hợp lệ."}), 400

    updated = LiveCallSessionModel.finish_session(ma_phien, user_id, reason)
    call_runtime.clear_room(ma_phien)
    _emit_socket_event(
        "call_ended",
        {
            "ma_phien": ma_phien,
            "ly_do_ket_thuc": reason,
            "actor_id": user_id,
            "auto_rematch": False,
            "post_call_seconds": POST_CALL_CARD_SECONDS if (updated and updated["loai_phien"] == "Ghép cặp") else 0,
        },
        room=f"call_{ma_phien}",
    )
    return jsonify(_make_json_safe({"ok": True, "session": updated}))


@live_call_bp.route("/api/sessions/<int:ma_phien>/chat", methods=["GET", "POST"])
@_api_login_required
def api_temp_chat(user_id: int, ma_phien: int):
    """TT-03-03: In-call temporary chat (max 50 messages, 72h TTL)."""
    if not LiveCallSessionModel.is_participant(ma_phien, user_id):
        return jsonify({"ok": False, "error": "Bạn không thuộc phiên gọi này."}), 403

    if request.method == "GET":
        return jsonify({"ok": True, "messages": temp_chat_buffer.get_messages(ma_phien)})

    payload = request.get_json(silent=True) or {}
    content = payload.get("content", "")
    user = LiveCallSessionModel.get_user_basic(user_id)
    sender_name = (user or {}).get("ten_hien_thi") or f"Người học #{user_id}"
    try:
        msg = temp_chat_buffer.add_message(ma_phien, user_id, sender_name, content)
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400

    try:
        LiveCallSessionModel.log_feature_event(user_id, "FEATURE_TEMP_CHAT", f"session:{ma_phien}", 1)
    except Exception:
        pass

    _emit_socket_event("call_chat_message", msg, room=f"call_{ma_phien}")
    return jsonify({"ok": True, "message": msg}), 201


@live_call_bp.route("/api/sessions/<int:ma_phien>/chat/evidence", methods=["GET"])
@_api_login_required
def api_temp_chat_evidence(user_id: int, ma_phien: int):
    """Return buffered temporary chat messages with SHA-256 hash for violation reporting."""
    if not LiveCallSessionModel.is_participant(ma_phien, user_id):
        return jsonify({"ok": False, "error": "Bạn không thuộc phiên gọi này."}), 403
    return jsonify({"ok": True, "evidence": temp_chat_buffer.export_evidence(ma_phien)})


@live_call_bp.route("/api/sessions/<int:ma_phien>/feature", methods=["POST"])
@_api_login_required
def api_log_feature(user_id: int, ma_phien: int):
    """TT-03-01 / TT-03-02: Log in-call feature usage (screen share, bg filter, mic/cam) for TKE-02-02."""
    if not LiveCallSessionModel.is_participant(ma_phien, user_id):
        return jsonify({"ok": False, "error": "Bạn không thuộc phiên gọi này."}), 403

    payload = request.get_json(silent=True) or {}
    feature = str(payload.get("feature", "")).strip()
    detail = str(payload.get("detail", "")).strip()

    allowed_features = {
        "screen_share": "FEATURE_SCREEN_SHARE",
        "bg_filter": "FEATURE_BG_FILTER",
        "mic_toggle": "FEATURE_MIC_TOGGLE",
        "cam_toggle": "FEATURE_CAM_TOGGLE",
        "icebreaker": "FEATURE_ICEBREAKER",
    }
    if feature not in allowed_features:
        return jsonify({"ok": False, "error": "Tính năng không hợp lệ."}), 400
    if feature == "bg_filter" and detail and detail not in ALLOWED_BG_FILTERS:
        return jsonify({"ok": False, "error": "Bộ lọc nền không hợp lệ."}), 400

    LiveCallSessionModel.log_feature_event(
        user_id,
        allowed_features[feature],
        detail or f"session:{ma_phien}",
        1,
    )
    return jsonify({"ok": True})


# ---------------------------------------------------------------------------
# REST APIs — Direct Friend Call (TT-02-01, TT-02-02)
# ---------------------------------------------------------------------------


@live_call_bp.route("/api/direct", methods=["POST"])
@_api_login_required
def api_direct_call_start(user_id: int):
    """TT-02-01: Start a direct friend call (30s ringing timeout, no Next)."""
    payload = request.get_json(silent=True) or {}
    callee_id = payload.get("friend_id")
    ma_chu_de = payload.get("ma_chu_de")
    if not callee_id:
        return jsonify({"ok": False, "error": "Thiếu mã bạn bè cần gọi."}), 400
    callee_id = int(callee_id)

    allowed, err = LiveCallSessionModel.are_active_friends_and_unblocked(user_id, callee_id)
    if not allowed:
        return jsonify({"ok": False, "error": err}), 403

    sess = LiveCallSessionModel.create_direct_friend_call(user_id, callee_id, ma_chu_de=ma_chu_de)
    ring_info = call_runtime.register_direct_ring(sess["ma_phien"], user_id, callee_id)
    caller = LiveCallSessionModel.get_user_basic(user_id)

    _emit_socket_event(
        "incoming_direct_call",
        {
            "ma_phien": sess["ma_phien"],
            "caller_id": user_id,
            "caller_name": (caller or {}).get("ten_hien_thi") or f"Người học #{user_id}",
            "caller_level": (caller or {}).get("ma_trinh_do"),
            "ring_timeout_seconds": ring_info["ring_timeout_seconds"],
            "room_url": url_for("live_call.room_page", ma_phien=sess["ma_phien"]),
        },
        room=f"user_{callee_id}",
    )

    return jsonify(
        _make_json_safe(
            {
                "ok": True,
                "session": sess,
                "ring_timeout_seconds": ring_info["ring_timeout_seconds"],
                "room_url": url_for("live_call.room_page", ma_phien=sess["ma_phien"]),
            }
        )
    ), 201


@live_call_bp.route("/api/direct/incoming", methods=["GET"])
@_api_login_required
def api_direct_call_incoming(user_id: int):
    """Fallback polling endpoint for incoming direct friend calls."""
    ring = call_runtime.get_incoming_ring_for_user(user_id)
    if not ring:
        return jsonify({"ok": True, "incoming": None})
    caller = LiveCallSessionModel.get_user_basic(ring["caller_id"]) if ring.get("caller_id") else None
    ring["caller_name"] = (caller or {}).get("ten_hien_thi") or f"Người học #{ring.get('caller_id')}"
    ring["room_url"] = url_for("live_call.room_page", ma_phien=ring["ma_phien"])
    return jsonify({"ok": True, "incoming": ring})


@live_call_bp.route("/api/direct/<int:ma_phien>/answer", methods=["POST"])
@_api_login_required
def api_direct_call_answer(user_id: int, ma_phien: int):
    """TT-02-02: Answer an incoming direct friend call."""
    if not LiveCallSessionModel.is_participant(ma_phien, user_id):
        return jsonify({"ok": False, "error": "Bạn không thuộc cuộc gọi này."}), 403
    if call_runtime.check_ring_expired(ma_phien):
        LiveCallSessionModel.finish_session(ma_phien, None, "Hết chuông", never_connected=True)
        call_runtime.clear_room(ma_phien)
        return jsonify({"ok": False, "error": "Cuộc gọi đã hết thời gian đổ chuông."}), 410

    updated = LiveCallSessionModel.mark_connected(ma_phien, user_id)
    call_runtime.user_joined(ma_phien, user_id, loai_phien="Gọi bạn bè")
    _emit_socket_event(
        "direct_call_answered",
        {"ma_phien": ma_phien, "callee_id": user_id},
        room=f"call_{ma_phien}",
    )
    return jsonify(
        _make_json_safe(
            {
                "ok": True,
                "session": updated,
                "room_url": url_for("live_call.room_page", ma_phien=ma_phien),
            }
        )
    )


@live_call_bp.route("/api/direct/<int:ma_phien>/reject", methods=["POST"])
@_api_login_required
def api_direct_call_reject(user_id: int, ma_phien: int):
    """TT-02-02: Reject an incoming direct friend call (never connected, 0 duration)."""
    if not LiveCallSessionModel.is_participant(ma_phien, user_id):
        return jsonify({"ok": False, "error": "Bạn không thuộc cuộc gọi này."}), 403

    updated = LiveCallSessionModel.finish_session(ma_phien, user_id, "Từ chối", never_connected=True)
    call_runtime.clear_room(ma_phien)
    _emit_socket_event(
        "call_ended",
        {"ma_phien": ma_phien, "ly_do_ket_thuc": "Từ chối", "actor_id": user_id},
        room=f"call_{ma_phien}",
    )
    return jsonify(_make_json_safe({"ok": True, "session": updated}))


@live_call_bp.route("/api/direct/<int:ma_phien>/cancel", methods=["POST"])
@_api_login_required
def api_direct_call_cancel(user_id: int, ma_phien: int):
    """TT-02-01: Cancel an outgoing ringing call or auto-timeout after 30s."""
    if not LiveCallSessionModel.is_participant(ma_phien, user_id):
        return jsonify({"ok": False, "error": "Bạn không thuộc cuộc gọi này."}), 403

    payload = request.get_json(silent=True) or {}
    reason = "Hết chuông" if payload.get("timeout") else "Hủy cuộc gọi"
    updated = LiveCallSessionModel.finish_session(ma_phien, user_id, reason, never_connected=True)
    call_runtime.clear_room(ma_phien)
    _emit_socket_event(
        "call_ended",
        {"ma_phien": ma_phien, "ly_do_ket_thuc": reason, "actor_id": user_id},
        room=f"call_{ma_phien}",
    )
    return jsonify(_make_json_safe({"ok": True, "session": updated}))

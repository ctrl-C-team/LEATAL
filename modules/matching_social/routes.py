"""Flask routes & REST APIs for modules/matching_social (KN-01-01 to KN-05-01)."""

from __future__ import annotations

import os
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
    send_from_directory,
    session,
    url_for,
)
from werkzeug.utils import secure_filename

from .models import (
    CatalogModel,
    ChatModel,
    FriendModel,
    LearnerSearchModel,
    MatchingCriteriaModel,
    MatchingDataModel,
)
from .services import (
    ChatContentService,
    matching_queue,
    presence_service,
)


matching_social_bp = Blueprint(
    "matching_social",
    __name__,
    url_prefix="/matching",
    template_folder="templates",
    static_folder="static",
)


def get_current_user_id() -> Optional[int]:
    """Read logged-in learner ID from Flask session."""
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
            return jsonify({"ok": False, "error": "Vui lòng đăng nhập để sử dụng tính năng này."}), 401
        presence_service.heartbeat(user_id)
        return fn(user_id, *args, **kwargs)

    return wrapper


def _page_login_required(fn: Callable) -> Callable:
    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any):
        user_id = get_current_user_id()
        if not user_id:
            if current_app.config.get("MATCHING_DEV_MODE"):
                return redirect(url_for("matching_social.dev_switch_page"))
            if "auth.login" in current_app.view_functions:
                return redirect(url_for("auth.login"))
            return redirect("/login")
        presence_service.heartbeat(user_id)
        return fn(user_id, *args, **kwargs)

    return wrapper


def _get_upload_dir() -> str:
    return os.path.join(current_app.root_path, "static", "uploads", "chat")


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


def _resolve_call_redirect(ma_phien: int) -> str:
    template = current_app.config.get("MATCHING_CALL_URL_TEMPLATE")
    if template:
        return template.format(session_id=ma_phien, ma_phien=ma_phien)
    for rule in current_app.url_map.iter_rules():
        if rule.rule.startswith("/call/") and "<" in rule.rule:
            return f"/call/{ma_phien}"
    return url_for("matching_social.call_handoff", ma_phien=ma_phien)


# ---------------------------------------------------------------------------
# Web Pages
# ---------------------------------------------------------------------------

@matching_social_bp.route("/")
@_page_login_required
def lobby_page(user_id: int):
    catalogs = CatalogModel.get_matching_catalogs()
    criteria = MatchingCriteriaModel.get_criteria(user_id)
    profile = MatchingDataModel.get_learner_match_profile(user_id)
    expand_seconds = CatalogModel.get_param_int("MATCH_EXPAND_SECONDS", 60)
    return render_template(
        "matching_social/lobby.html",
        current_user=profile,
        catalogs=catalogs,
        criteria=criteria,
        expand_seconds=expand_seconds,
        dev_mode=bool(current_app.config.get("MATCHING_DEV_MODE")),
    )


@matching_social_bp.route("/friends")
@_page_login_required
def friends_page(user_id: int):
    profile = MatchingDataModel.get_learner_match_profile(user_id)
    friends = FriendModel.list_friends(user_id)
    for f in friends:
        f["is_online"] = presence_service.is_online(f["ma_nguoi_dung"], bool(f["cho_phep_hien_online"]))
    reqs = FriendModel.list_requests(user_id)
    return render_template(
        "matching_social/friends.html",
        current_user=profile,
        friends=friends,
        incoming_requests=reqs["incoming"],
        outgoing_requests=reqs["outgoing"],
        dev_mode=bool(current_app.config.get("MATCHING_DEV_MODE")),
    )


@matching_social_bp.route("/chat")
@matching_social_bp.route("/chat/<int:conversation_id>")
@_page_login_required
def chat_page(user_id: int, conversation_id: Optional[int] = None):
    profile = MatchingDataModel.get_learner_match_profile(user_id)
    conversations = ChatModel.get_conversations(user_id)
    for c in conversations:
        c["is_online"] = presence_service.is_online(c["friend_id"], bool(c["cho_phep_hien_online"]))

    selected_id = conversation_id or (conversations[0]["ma_cuoc_tro_chuyen"] if conversations else None)
    return render_template(
        "matching_social/chat.html",
        current_user=profile,
        conversations=conversations,
        selected_conversation_id=selected_id,
        dev_mode=bool(current_app.config.get("MATCHING_DEV_MODE")),
    )


@matching_social_bp.route("/call-handoff/<int:ma_phien>")
@_page_login_required
def call_handoff(user_id: int, ma_phien: int):
    overview = MatchingDataModel.get_session_overview(ma_phien, user_id)
    if not overview:
        return "Không tìm thấy phiên luyện tập hoặc bạn không thuộc phiên này.", 404
    profile = MatchingDataModel.get_learner_match_profile(user_id)
    return render_template(
        "matching_social/call_handoff.html",
        current_user=profile,
        session_info=overview,
        dev_mode=bool(current_app.config.get("MATCHING_DEV_MODE")),
    )


@matching_social_bp.route("/uploads/chat/<path:filename>")
@_page_login_required
def serve_chat_upload(user_id: int, filename: str):
    safe_name = secure_filename(filename)
    return send_from_directory(_get_upload_dir(), safe_name)


# ---------------------------------------------------------------------------
# KN-01-01: Matching Criteria APIs
# ---------------------------------------------------------------------------

@matching_social_bp.route("/api/criteria", methods=["GET"])
@_api_login_required
def api_get_criteria(user_id: int):
    return jsonify({
        "ok": True,
        "criteria": MatchingCriteriaModel.get_criteria(user_id),
        "catalogs": CatalogModel.get_matching_catalogs(),
    })


@matching_social_bp.route("/api/criteria", methods=["POST", "PUT"])
@_api_login_required
def api_save_criteria(user_id: int):
    payload = request.get_json(silent=True) or {}
    saved = MatchingCriteriaModel.save_criteria(
        user_id=user_id,
        ma_trinh_do_tu=payload.get("ma_trinh_do_tu"),
        ma_trinh_do_den=payload.get("ma_trinh_do_den"),
        ma_quoc_gia=payload.get("ma_quoc_gia"),
        age_groups=payload.get("age_groups") or [],
        topics=payload.get("topics") or [],
    )
    return jsonify({"ok": True, "criteria": saved})


# ---------------------------------------------------------------------------
# KN-02-01..03: Matching Queue APIs
# ---------------------------------------------------------------------------

@matching_social_bp.route("/api/queue/start", methods=["POST"])
@_api_login_required
def api_queue_start(user_id: int):
    try:
        res = matching_queue.start_search(user_id)
    except PermissionError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 403
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400

    if res.get("status") == "matched":
        res["redirect_url"] = _resolve_call_redirect(res["session_id"])
        partner_id = res.get("partner_id")
        if partner_id:
            _emit_socket_event(
                "match_found",
                {
                    "session_id": res["session_id"],
                    "ma_chu_de": res.get("ma_chu_de"),
                    "redirect_url": _resolve_call_redirect(res["session_id"]),
                },
                room=f"user_{partner_id}",
            )
    return jsonify({"ok": True, **res})


@matching_social_bp.route("/api/queue/status", methods=["GET"])
@_api_login_required
def api_queue_status(user_id: int):
    res = matching_queue.get_status(user_id)
    if res.get("status") == "matched":
        res["redirect_url"] = _resolve_call_redirect(res["session_id"])
    return jsonify({"ok": True, **res})


@matching_social_bp.route("/api/queue/expand", methods=["POST"])
@_api_login_required
def api_queue_expand(user_id: int):
    res = matching_queue.expand_search(user_id)
    if res.get("status") == "matched":
        res["redirect_url"] = _resolve_call_redirect(res["session_id"])
        partner_id = res.get("partner_id")
        if partner_id:
            _emit_socket_event(
                "match_found",
                {
                    "session_id": res["session_id"],
                    "ma_chu_de": res.get("ma_chu_de"),
                    "redirect_url": _resolve_call_redirect(res["session_id"]),
                },
                room=f"user_{partner_id}",
            )
    return jsonify({"ok": True, **res})


@matching_social_bp.route("/api/queue/cancel", methods=["POST"])
@_api_login_required
def api_queue_cancel(user_id: int):
    res = matching_queue.cancel_search(user_id)
    return jsonify({"ok": True, **res})


# ---------------------------------------------------------------------------
# KN-03-01..03: Friend Request & Friend List APIs
# ---------------------------------------------------------------------------

@matching_social_bp.route("/api/friends", methods=["GET"])
@_api_login_required
def api_friends_list(user_id: int):
    friends = FriendModel.list_friends(user_id)
    for f in friends:
        f["is_online"] = presence_service.is_online(f["ma_nguoi_dung"], bool(f["cho_phep_hien_online"]))
    reqs = FriendModel.list_requests(user_id)
    return jsonify({"ok": True, "friends": friends, **reqs})


@matching_social_bp.route("/api/friends/request", methods=["POST"])
@_api_login_required
def api_send_friend_request(user_id: int):
    payload = request.get_json(silent=True) or {}
    target_id = payload.get("receiver_id")
    try:
        receiver_id = int(target_id)
        row = FriendModel.send_friend_request(user_id, receiver_id, payload.get("loi_nhan_ngan"))
    except (TypeError, ValueError) as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400

    _emit_socket_event("friend_request_received", {"from_user_id": user_id}, room=f"user_{receiver_id}")
    return jsonify({"ok": True, "request": row}), 201


@matching_social_bp.route("/api/friends/request/<int:request_id>/<action>", methods=["POST"])
@_api_login_required
def api_respond_friend_request(user_id: int, request_id: int, action: str):
    try:
        result = FriendModel.respond_request(request_id, user_id, action)
    except PermissionError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 403
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    return jsonify({"ok": True, "result": result})


@matching_social_bp.route("/api/friends/<int:friend_id>", methods=["DELETE"])
@_api_login_required
def api_unfriend(user_id: int, friend_id: int):
    removed = FriendModel.unfriend(user_id, friend_id)
    if not removed:
        return jsonify({"ok": False, "error": "Không tìm thấy quan hệ bạn bè đang hoạt động."}), 404
    return jsonify({"ok": True})


# ---------------------------------------------------------------------------
# KN-04-01..02: 1-1 Friend Chat APIs
# ---------------------------------------------------------------------------

@matching_social_bp.route("/api/chat/conversations", methods=["GET"])
@_api_login_required
def api_conversations(user_id: int):
    conversations = ChatModel.get_conversations(user_id)
    for c in conversations:
        c["is_online"] = presence_service.is_online(c["friend_id"], bool(c["cho_phep_hien_online"]))
    return jsonify({"ok": True, "conversations": conversations})


@matching_social_bp.route("/api/chat/<int:conversation_id>/messages", methods=["GET"])
@_api_login_required
def api_get_messages(user_id: int, conversation_id: int):
    before_id = request.args.get("before_id", type=int)
    limit = request.args.get("limit", default=30, type=int)
    try:
        data = ChatModel.get_messages(conversation_id, user_id, before_id=before_id, limit=limit)
    except PermissionError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 403

    partner = data["partner"]
    partner["is_online"] = presence_service.is_online(
        partner["ma_nguoi_dung"],
        bool(partner.get("cho_phep_hien_online")),
    )
    return jsonify({"ok": True, **data})


@matching_social_bp.route("/api/chat/<int:conversation_id>/messages", methods=["POST"])
@_api_login_required
def api_send_message(user_id: int, conversation_id: int):
    if request.content_type and "multipart/form-data" in request.content_type:
        text = request.form.get("noi_dung", "").strip()
        uploaded = request.files.get("file")
        if uploaded and uploaded.filename:
            try:
                msg_type, file_url = ChatContentService.save_uploaded_file(uploaded, _get_upload_dir())
            except ValueError as exc:
                return jsonify({"ok": False, "error": str(exc)}), 400
        else:
            msg_type, file_url = "Văn bản", None
    else:
        payload = request.get_json(silent=True) or {}
        text = (payload.get("noi_dung") or "").strip()
        msg_type = payload.get("loai_tin_nhan") or "Văn bản"
        file_url = payload.get("duong_dan_tep")

    banned = ChatContentService.check_banned_keywords(text)
    if banned:
        return jsonify({"ok": False, "error": f"Tin nhắn chứa từ khóa không phù hợp: '{banned}'."}), 400

    try:
        msg = ChatModel.send_message(
            conversation_id=conversation_id,
            sender_id=user_id,
            loai_tin_nhan=msg_type,
            noi_dung=text or None,
            duong_dan_tep=file_url,
        )
    except PermissionError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 403
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400

    safe_msg = _make_json_safe(msg)
    _emit_socket_event("new_chat_message", safe_msg, room=f"conv_{conversation_id}")
    if safe_msg.get("receiver_id"):
        _emit_socket_event("chat_notification", safe_msg, room=f"user_{safe_msg['receiver_id']}")
    return jsonify({"ok": True, "message": safe_msg}), 201


@matching_social_bp.route("/api/chat/<int:conversation_id>/seen", methods=["POST"])
@_api_login_required
def api_mark_seen(user_id: int, conversation_id: int):
    seen_ids = ChatModel.mark_as_seen(conversation_id, user_id)
    if seen_ids:
        _emit_socket_event(
            "messages_seen",
            {"conversation_id": conversation_id, "viewer_id": user_id, "message_ids": seen_ids},
            room=f"conv_{conversation_id}",
        )
    return jsonify({"ok": True, "seen_ids": seen_ids})


@matching_social_bp.route("/api/chat/messages/<int:message_id>/react", methods=["POST"])
@_api_login_required
def api_react_message(user_id: int, message_id: int):
    payload = request.get_json(silent=True) or {}
    emoji = payload.get("emoji", "")
    try:
        reactions = ChatModel.toggle_reaction(message_id, user_id, emoji)
    except PermissionError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 403
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    return jsonify({"ok": True, "reactions": reactions})


# ---------------------------------------------------------------------------
# KN-05-01: Learner Search & Privacy-filtered Profile APIs
# ---------------------------------------------------------------------------

@matching_social_bp.route("/api/learners/search", methods=["GET"])
@_api_login_required
def api_search_learners(user_id: int):
    q = request.args.get("q", "")
    learners = LearnerSearchModel.search_learners(user_id, q)
    for item in learners:
        item["is_online"] = presence_service.is_online(
            item["ma_nguoi_dung"],
            bool(item.get("cho_phep_hien_online")),
        )
    return jsonify({"ok": True, "learners": learners})


@matching_social_bp.route("/api/learners/<int:target_id>", methods=["GET"])
@_api_login_required
def api_learner_profile(user_id: int, target_id: int):
    profile = LearnerSearchModel.get_public_profile(user_id, target_id)
    if not profile:
        return jsonify({"ok": False, "error": "Không tìm thấy người học hoặc không thể hiển thị."}), 404
    profile["is_online"] = presence_service.is_online(
        profile["ma_nguoi_dung"],
        bool(profile.get("cho_phep_hien_online")),
    )
    return jsonify({"ok": True, "profile": profile})


# ---------------------------------------------------------------------------
# Standalone Dev Helper (active only when MATCHING_DEV_MODE=True)
# ---------------------------------------------------------------------------

@matching_social_bp.route("/dev-switch", methods=["GET", "POST"])
def dev_switch_page():
    if not current_app.config.get("MATCHING_DEV_MODE"):
        return "Not found", 404

    from .db import db_cursor

    if request.method == "POST":
        uid = request.form.get("user_id", type=int)
        if uid:
            session["user_id"] = uid
            session["ma_nguoi_dung"] = uid
            return redirect(url_for("matching_social.lobby_page"))

    users = []
    db_error = None
    try:
        with db_cursor() as cur:
            cur.execute(
                "SELECT ma_nguoi_dung, email, ten_hien_thi, ma_trinh_do, trang_thai_tai_khoan "
                "FROM nguoi_dung ORDER BY ma_nguoi_dung LIMIT 20;"
            )
            users = [dict(r) for r in cur.fetchall()]
    except Exception as exc:
        db_error = str(exc)

    return render_template(
        "matching_social/dev_switch.html",
        users=users,
        db_error=db_error,
        current_user_id=get_current_user_id(),
    )
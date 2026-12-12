"""Domain services for modules/live_call (TT-01-01 to TT-03-03).

Handles:
- Temporary in-call chat buffer (max 50 messages per session, 72h TTL for moderation evidence).
- Auto-reconnect grace period tracking (default 15s from tham_so.RECONNECT_TIMEOUT_SECONDS).
- Direct friend call ringing tracker (default 30s from tham_so.FRIEND_CALL_RING_SECONDS).
- Post-call card countdown configuration (60s for matched calls; disabled for direct friend calls).
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Optional

from .models import LiveCallParamModel, LiveCallSessionModel


TEMP_CHAT_MAX_MESSAGES = 50
TEMP_CHAT_TTL_SECONDS = 72 * 3600  # 72 hours
POST_CALL_CARD_SECONDS = 60
ALLOWED_BG_FILTERS = {"none", "blur", "warm", "cool", "grayscale"}


@dataclass
class TempChatMessage:
    message_id: int
    ma_phien: int
    sender_id: int
    sender_name: str
    content: str
    created_at: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "message_id": self.message_id,
            "ma_phien": self.ma_phien,
            "sender_id": self.sender_id,
            "sender_name": self.sender_name,
            "content": self.content,
            "created_at": self.created_at,
        }


class TempChatBufferService:
    """In-memory ring buffer storing up to 50 temporary messages per session for 72 hours."""

    def __init__(
        self,
        max_messages: int = TEMP_CHAT_MAX_MESSAGES,
        ttl_seconds: int = TEMP_CHAT_TTL_SECONDS,
    ) -> None:
        self._lock = threading.Lock()
        self._max_messages = max_messages
        self._ttl_seconds = ttl_seconds
        self._buffers: dict[int, deque[TempChatMessage]] = {}
        self._last_updated: dict[int, float] = {}
        self._seq: int = 0

    def _purge_expired_locked(self, now: float) -> None:
        expired = [
            sid
            for sid, ts in self._last_updated.items()
            if (now - ts) > self._ttl_seconds
        ]
        for sid in expired:
            self._buffers.pop(sid, None)
            self._last_updated.pop(sid, None)

    def add_message(
        self,
        ma_phien: int,
        sender_id: int,
        sender_name: str,
        content: str,
        now: Optional[float] = None,
    ) -> dict[str, Any]:
        text = (content or "").strip()
        if not text:
            raise ValueError("Nội dung tin nhắn không được để trống.")
        if len(text) > 500:
            raise ValueError("Tin nhắn tạm thời tối đa 500 ký tự.")

        ts = now if now is not None else time.time()
        with self._lock:
            self._purge_expired_locked(ts)
            self._seq += 1
            buf = self._buffers.setdefault(ma_phien, deque(maxlen=self._max_messages))
            msg = TempChatMessage(
                message_id=self._seq,
                ma_phien=ma_phien,
                sender_id=sender_id,
                sender_name=sender_name,
                content=text,
                created_at=ts,
            )
            buf.append(msg)
            self._last_updated[ma_phien] = ts
            return msg.to_dict()

    def get_messages(self, ma_phien: int, now: Optional[float] = None) -> list[dict[str, Any]]:
        ts = now if now is not None else time.time()
        with self._lock:
            self._purge_expired_locked(ts)
            buf = self._buffers.get(ma_phien)
            if not buf:
                return []
            return [m.to_dict() for m in buf]

    def export_evidence(self, ma_phien: int, now: Optional[float] = None) -> dict[str, Any]:
        """Export buffered messages + SHA-256 hash for moderation/reporting (BV-01-01)."""
        messages = self.get_messages(ma_phien, now=now)
        payload = json.dumps(messages, ensure_ascii=False, sort_keys=True)
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        return {
            "ma_phien": ma_phien,
            "message_count": len(messages),
            "messages": messages,
            "sha256": digest,
        }


@dataclass
class ActiveCallRuntime:
    ma_phien: int
    loai_phien: str
    connected_users: set[int] = field(default_factory=set)
    disconnected_at: dict[int, float] = field(default_factory=dict)
    ring_started_at: Optional[float] = None
    ring_timeout_seconds: int = 30
    caller_id: Optional[int] = None
    callee_id: Optional[int] = None


class CallRuntimeManager:
    """Tracks live call room presence, 15s reconnect window, and 30s direct-call ringing."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._rooms: dict[int, ActiveCallRuntime] = {}

    def get_reconnect_timeout(self) -> int:
        return LiveCallParamModel.get_param_int("RECONNECT_TIMEOUT_SECONDS", 15)

    def get_ring_timeout(self) -> int:
        return LiveCallParamModel.get_param_int("FRIEND_CALL_RING_SECONDS", 30)

    def register_direct_ring(
        self,
        ma_phien: int,
        caller_id: int,
        callee_id: int,
        now: Optional[float] = None,
    ) -> dict[str, Any]:
        ts = now if now is not None else time.time()
        ring_timeout = self.get_ring_timeout()
        with self._lock:
            rt = ActiveCallRuntime(
                ma_phien=ma_phien,
                loai_phien="Gọi bạn bè",
                connected_users={caller_id},
                ring_started_at=ts,
                ring_timeout_seconds=ring_timeout,
                caller_id=caller_id,
                callee_id=callee_id,
            )
            self._rooms[ma_phien] = rt
        return {
            "ma_phien": ma_phien,
            "caller_id": caller_id,
            "callee_id": callee_id,
            "ring_timeout_seconds": ring_timeout,
            "ring_started_at": ts,
        }

    def check_ring_expired(self, ma_phien: int, now: Optional[float] = None) -> bool:
        ts = now if now is not None else time.time()
        with self._lock:
            rt = self._rooms.get(ma_phien)
            if not rt or rt.ring_started_at is None:
                return False
            if rt.callee_id in rt.connected_users:
                return False
            return (ts - rt.ring_started_at) >= rt.ring_timeout_seconds

    def get_incoming_ring_for_user(self, user_id: int, now: Optional[float] = None) -> Optional[dict[str, Any]]:
        ts = now if now is not None else time.time()
        expired_sessions: list[int] = []
        found: Optional[dict[str, Any]] = None
        with self._lock:
            for sid, rt in list(self._rooms.items()):
                if rt.callee_id != user_id or rt.ring_started_at is None:
                    continue
                elapsed = ts - rt.ring_started_at
                if elapsed >= rt.ring_timeout_seconds:
                    expired_sessions.append(sid)
                    continue
                if user_id not in rt.connected_users:
                    found = {
                        "ma_phien": sid,
                        "caller_id": rt.caller_id,
                        "callee_id": rt.callee_id,
                        "remaining_seconds": max(0, int(rt.ring_timeout_seconds - elapsed)),
                    }
                    break
            for sid in expired_sessions:
                self._rooms.pop(sid, None)

        for sid in expired_sessions:
            try:
                LiveCallSessionModel.finish_session(sid, None, "Hết chuông", never_connected=True)
            except Exception:
                pass
        return found

    def user_joined(self, ma_phien: int, user_id: int, loai_phien: str = "Ghép cặp") -> dict[str, Any]:
        with self._lock:
            rt = self._rooms.get(ma_phien)
            if not rt:
                rt = ActiveCallRuntime(ma_phien=ma_phien, loai_phien=loai_phien)
                self._rooms[ma_phien] = rt
            was_reconnecting = user_id in rt.disconnected_at
            rt.disconnected_at.pop(user_id, None)
            rt.connected_users.add(user_id)
            if rt.callee_id == user_id:
                rt.ring_started_at = None
            return {
                "ma_phien": ma_phien,
                "connected_users": sorted(rt.connected_users),
                "reconnected": was_reconnecting,
                "both_connected": len(rt.connected_users) >= 2,
            }

    def user_disconnected(
        self,
        ma_phien: int,
        user_id: int,
        now: Optional[float] = None,
    ) -> dict[str, Any]:
        ts = now if now is not None else time.time()
        timeout = self.get_reconnect_timeout()
        with self._lock:
            rt = self._rooms.get(ma_phien)
            if not rt:
                return {"ma_phien": ma_phien, "timeout_seconds": timeout, "tracked": False}
            rt.connected_users.discard(user_id)
            rt.disconnected_at[user_id] = ts
            return {
                "ma_phien": ma_phien,
                "user_id": user_id,
                "timeout_seconds": timeout,
                "tracked": True,
            }

    def is_reconnect_expired(
        self,
        ma_phien: int,
        user_id: int,
        now: Optional[float] = None,
    ) -> bool:
        ts = now if now is not None else time.time()
        timeout = self.get_reconnect_timeout()
        with self._lock:
            rt = self._rooms.get(ma_phien)
            if not rt or user_id not in rt.disconnected_at:
                return False
            return (ts - rt.disconnected_at[user_id]) >= timeout

    def clear_room(self, ma_phien: int) -> None:
        with self._lock:
            self._rooms.pop(ma_phien, None)

    def get_rooms_for_user(self, user_id: int) -> list[int]:
        with self._lock:
            return [
                sid
                for sid, rt in self._rooms.items()
                if user_id in rt.connected_users
            ]


temp_chat_buffer = TempChatBufferService()
call_runtime = CallRuntimeManager()

"""Business logic services for matching_social (KN-01 to KN-05)."""

from __future__ import annotations

import os
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Optional

from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from .models import (
    CatalogModel,
    MatchingDataModel,
)


ALLOWED_EXTENSIONS: dict[str, str] = {
    "png": "Ảnh",
    "jpg": "Ảnh",
    "jpeg": "Ảnh",
    "gif": "Ảnh",
    "webp": "Ảnh",
    "mp3": "Âm thanh",
    "wav": "Âm thanh",
    "ogg": "Âm thanh",
    "m4a": "Âm thanh",
    "mp4": "Video",
    "webm": "Video",
    "pdf": "Tài liệu",
    "txt": "Tài liệu",
    "doc": "Tài liệu",
    "docx": "Tài liệu",
}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB


def _one_way_compatibility(
    seeker: dict[str, Any],
    candidate: dict[str, Any],
    expanded: bool = False,
) -> tuple[bool, float, Optional[str]]:
    """Evaluate how well `candidate` fits `seeker`'s criteria.

    Priority weights: Topics (40) > Level (25) > Goal (15) > Age Group (12) > Country (8).
    Returns (is_eligible, score, shared_topic).
    """
    criteria = seeker.get("criteria") or {}
    seeker_topics = set(criteria.get("topics") or seeker.get("interests") or [])
    candidate_topics = set(candidate.get("interests") or [])
    shared_topics = sorted(seeker_topics & candidate_topics)

    # 1. Topics (40 pts)
    if criteria.get("topics"):
        if not shared_topics and not expanded:
            return False, 0.0, None
        topic_score = min(40.0, 25.0 + 5.0 * len(shared_topics)) if shared_topics else 0.0
    else:
        topic_score = min(40.0, 20.0 + 5.0 * len(shared_topics)) if shared_topics else 10.0

    # 2. Level range (25 pts)
    lvl_from = criteria.get("thu_tu_tu")
    lvl_to = criteria.get("thu_tu_den")
    cand_lvl = candidate.get("trinh_do_thu_tu")
    if lvl_from is not None or lvl_to is not None:
        if cand_lvl is None:
            if not expanded:
                return False, 0.0, None
            level_score = 5.0
        else:
            lo = lvl_from if lvl_from is not None else cand_lvl
            hi = lvl_to if lvl_to is not None else cand_lvl
            if lo <= cand_lvl <= hi:
                level_score = 25.0
            elif expanded:
                distance = min(abs(cand_lvl - lo), abs(cand_lvl - hi))
                level_score = max(0.0, 15.0 - 5.0 * distance)
            else:
                return False, 0.0, None
    else:
        seeker_lvl = seeker.get("trinh_do_thu_tu")
        if seeker_lvl is not None and cand_lvl is not None:
            level_score = max(5.0, 25.0 - 5.0 * abs(seeker_lvl - cand_lvl))
        else:
            level_score = 12.5

    # 3. Goal (15 pts)
    if seeker.get("ma_muc_tieu") and candidate.get("ma_muc_tieu"):
        goal_score = 15.0 if seeker["ma_muc_tieu"] == candidate["ma_muc_tieu"] else 4.0
    else:
        goal_score = 7.5

    # 4. Age group (12 pts)
    wanted_ages = set(criteria.get("age_groups") or [])
    cand_age_group = candidate.get("ma_nhom_tuoi")
    if wanted_ages:
        if cand_age_group in wanted_ages:
            age_score = 12.0
        elif expanded:
            age_score = 3.0
        else:
            return False, 0.0, None
    else:
        age_score = 12.0 if (seeker.get("ma_nhom_tuoi") and seeker.get("ma_nhom_tuoi") == cand_age_group) else 6.0

    # 5. Country / Region (8 pts)
    wanted_country = criteria.get("ma_quoc_gia")
    cand_country = candidate.get("ma_quoc_gia")
    if wanted_country:
        if cand_country and cand_country.upper() == wanted_country.upper():
            country_score = 8.0
        elif expanded:
            country_score = 2.0
        else:
            return False, 0.0, None
    else:
        country_score = 8.0 if (seeker.get("ma_quoc_gia") and seeker.get("ma_quoc_gia") == cand_country) else 4.0

    best_topic = shared_topics[0] if shared_topics else (
        next(iter(seeker_topics), None) or next(iter(candidate_topics), None)
    )
    return True, round(topic_score + level_score + goal_score + age_score + country_score, 2), best_topic


def compute_compatibility_score(
    user_a: dict[str, Any],
    user_b: dict[str, Any],
    expanded_a: bool = False,
    expanded_b: bool = False,
) -> tuple[bool, float, Optional[str]]:
    """Compute symmetric 2-way compatibility score between two learners."""
    ok_ab, score_ab, topic_ab = _one_way_compatibility(user_a, user_b, expanded=expanded_a)
    if not ok_ab:
        return False, 0.0, None

    ok_ba, score_ba, topic_ba = _one_way_compatibility(user_b, user_a, expanded=expanded_b)
    if not ok_ba:
        return False, 0.0, None

    avg_score = round((score_ab + score_ba) / 2.0, 2)
    return True, avg_score, topic_ab or topic_ba


@dataclass
class QueueEntry:
    user_id: int
    profile: dict[str, Any]
    excluded_ids: set[int]
    joined_at: float = field(default_factory=time.time)
    expanded: bool = False


@dataclass
class MatchResult:
    ma_phien: int
    partner_id: int
    partner_name: str
    ma_chu_de: Optional[str]
    score: float


class MatchingQueueService:
    """Thread-safe in-memory matching queue backed by PostgreSQL sessions."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._waiting: dict[int, QueueEntry] = {}
        self._matched: dict[int, MatchResult] = {}

    def _get_expand_seconds(self) -> int:
        try:
            return CatalogModel.get_param_int("MATCH_EXPAND_SECONDS", 60)
        except Exception:
            return 60

    def _find_best_partner_locked(self, seeker: QueueEntry) -> Optional[tuple[QueueEntry, float, Optional[str]]]:
        best_candidate: Optional[QueueEntry] = None
        best_score = -1.0
        best_topic: Optional[str] = None

        for other_id, other in self._waiting.items():
            if other_id == seeker.user_id:
                continue
            if other_id in seeker.excluded_ids or seeker.user_id in other.excluded_ids:
                continue

            compatible, score, shared_topic = compute_compatibility_score(
                seeker.profile,
                other.profile,
                expanded_a=seeker.expanded,
                expanded_b=other.expanded,
            )
            if not compatible:
                continue

            # Small wait-time bonus (up to +5) to prevent starvation
            wait_bonus = min(5.0, (time.time() - other.joined_at) / 30.0)
            total = score + wait_bonus
            if total > best_score:
                best_score = total
                best_candidate = other
                best_topic = shared_topic

        if not best_candidate:
            return None
        return best_candidate, round(best_score, 2), best_topic

    def _pair_entries_locked(
        self,
        entry_a: QueueEntry,
        entry_b: QueueEntry,
        score: float,
        ma_chu_de: Optional[str],
    ) -> MatchResult:
        ma_phien = MatchingDataModel.create_matched_session(
            entry_a.user_id,
            entry_b.user_id,
            ma_chu_de=ma_chu_de,
        )
        self._waiting.pop(entry_a.user_id, None)
        self._waiting.pop(entry_b.user_id, None)

        name_a = entry_a.profile.get("ten_hien_thi") or f"Người học #{entry_a.user_id}"
        name_b = entry_b.profile.get("ten_hien_thi") or f"Người học #{entry_b.user_id}"

        res_a = MatchResult(
            ma_phien=ma_phien,
            partner_id=entry_b.user_id,
            partner_name=name_b,
            ma_chu_de=ma_chu_de,
            score=score,
        )
        res_b = MatchResult(
            ma_phien=ma_phien,
            partner_id=entry_a.user_id,
            partner_name=name_a,
            ma_chu_de=ma_chu_de,
            score=score,
        )
        self._matched[entry_a.user_id] = res_a
        self._matched[entry_b.user_id] = res_b
        return res_a

    def start_search(self, user_id: int) -> dict[str, Any]:
        restriction = MatchingDataModel.is_user_restricted_from_matching(user_id)
        if restriction:
            raise PermissionError(restriction)

        profile = MatchingDataModel.get_learner_match_profile(user_id)
        if not profile:
            raise ValueError("Không tìm thấy hồ sơ người học.")

        excluded_ids = MatchingDataModel.get_excluded_partner_ids(user_id, next_cooldown_minutes=30)

        with self._lock:
            self._matched.pop(user_id, None)
            entry = QueueEntry(
                user_id=user_id,
                profile=profile,
                excluded_ids=excluded_ids,
                joined_at=time.time(),
                expanded=False,
            )
            self._waiting[user_id] = entry

            match = self._find_best_partner_locked(entry)
            if match:
                partner_entry, score, shared_topic = match
                res = self._pair_entries_locked(entry, partner_entry, score, shared_topic)
                return {
                    "status": "matched",
                    "session_id": res.ma_phien,
                    "partner_id": res.partner_id,
                    "partner_name": res.partner_name,
                    "ma_chu_de": res.ma_chu_de,
                    "score": res.score,
                }

        return {
            "status": "searching",
            "elapsed_seconds": 0,
            "expand_threshold_seconds": self._get_expand_seconds(),
            "suggest_expand": False,
            "expanded": False,
        }

    def get_status(self, user_id: int) -> dict[str, Any]:
        expand_seconds = self._get_expand_seconds()
        with self._lock:
            matched = self._matched.get(user_id)
            if matched:
                return {
                    "status": "matched",
                    "session_id": matched.ma_phien,
                    "partner_id": matched.partner_id,
                    "partner_name": matched.partner_name,
                    "ma_chu_de": matched.ma_chu_de,
                    "score": matched.score,
                }

            entry = self._waiting.get(user_id)
            if not entry:
                return {"status": "idle"}

            match = self._find_best_partner_locked(entry)
            if match:
                partner_entry, score, shared_topic = match
                res = self._pair_entries_locked(entry, partner_entry, score, shared_topic)
                return {
                    "status": "matched",
                    "session_id": res.ma_phien,
                    "partner_id": res.partner_id,
                    "partner_name": res.partner_name,
                    "ma_chu_de": res.ma_chu_de,
                    "score": res.score,
                }

            elapsed = int(time.time() - entry.joined_at)
            return {
                "status": "searching",
                "elapsed_seconds": elapsed,
                "expand_threshold_seconds": expand_seconds,
                "suggest_expand": (elapsed >= expand_seconds) and (not entry.expanded),
                "expanded": entry.expanded,
                "waiting_count": len(self._waiting),
            }

    def expand_search(self, user_id: int) -> dict[str, Any]:
        with self._lock:
            matched = self._matched.get(user_id)
            if matched:
                return {
                    "status": "matched",
                    "session_id": matched.ma_phien,
                    "partner_id": matched.partner_id,
                    "partner_name": matched.partner_name,
                    "ma_chu_de": matched.ma_chu_de,
                    "score": matched.score,
                }

            entry = self._waiting.get(user_id)
            if not entry:
                return {"status": "idle"}

            entry.expanded = True
            match = self._find_best_partner_locked(entry)
            if match:
                partner_entry, score, shared_topic = match
                res = self._pair_entries_locked(entry, partner_entry, score, shared_topic)
                return {
                    "status": "matched",
                    "session_id": res.ma_phien,
                    "partner_id": res.partner_id,
                    "partner_name": res.partner_name,
                    "ma_chu_de": res.ma_chu_de,
                    "score": res.score,
                }

            elapsed = int(time.time() - entry.joined_at)
            return {
                "status": "searching",
                "elapsed_seconds": elapsed,
                "expand_threshold_seconds": self._get_expand_seconds(),
                "suggest_expand": False,
                "expanded": True,
            }

    def cancel_search(self, user_id: int) -> dict[str, Any]:
        with self._lock:
            self._waiting.pop(user_id, None)
            self._matched.pop(user_id, None)
        return {"status": "idle"}


class PresenceService:
    """Track online status in memory and respect cai_dat_rieng_tu.hien_trang_thai_truc_tuyen."""

    TTL_SECONDS = 45

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._last_seen: dict[int, float] = {}
        self._socket_counts: dict[int, int] = {}

    def heartbeat(self, user_id: int) -> None:
        with self._lock:
            self._last_seen[user_id] = time.time()

    def socket_connected(self, user_id: int) -> None:
        with self._lock:
            self._socket_counts[user_id] = self._socket_counts.get(user_id, 0) + 1
            self._last_seen[user_id] = time.time()

    def socket_disconnected(self, user_id: int) -> None:
        with self._lock:
            count = self._socket_counts.get(user_id, 0)
            if count <= 1:
                self._socket_counts.pop(user_id, None)
            else:
                self._socket_counts[user_id] = count - 1

    def is_online(self, user_id: int, allow_show_online: bool) -> bool:
        if not allow_show_online:
            return False
        with self._lock:
            if self._socket_counts.get(user_id, 0) > 0:
                return True
            ts = self._last_seen.get(user_id)
            return bool(ts and (time.time() - ts) <= self.TTL_SECONDS)


class ChatContentService:
    """Validate chat text (banned keywords) and uploaded files."""

    @staticmethod
    def check_banned_keywords(text: str) -> Optional[str]:
        if not text:
            return None
        lower_text = text.lower()
        try:
            keywords = CatalogModel.get_banned_keywords()
        except Exception:
            keywords = []
        for kw in keywords:
            if kw and re.search(rf"\b{re.escape(kw.lower())}\b", lower_text):
                return kw
        return None

    @staticmethod
    def save_uploaded_file(file_storage: FileStorage, upload_dir: str) -> tuple[str, str]:
        """Validate extension & size, save to upload_dir, return (message_type, relative_url)."""
        if not file_storage or not file_storage.filename:
            raise ValueError("Chưa chọn tệp đính kèm.")

        filename = secure_filename(file_storage.filename)
        if "." not in filename:
            raise ValueError("Tên tệp không hợp lệ.")
        ext = filename.rsplit(".", 1)[1].lower()
        msg_type = ALLOWED_EXTENSIONS.get(ext)
        if not msg_type:
            raise ValueError(f"Định dạng .{ext} không được hỗ trợ.")

        file_storage.stream.seek(0, os.SEEK_END)
        size = file_storage.stream.tell()
        file_storage.stream.seek(0)
        if size <= 0 or size > MAX_UPLOAD_BYTES:
            raise ValueError("Dung lượng tệp phải lớn hơn 0 và không vượt quá 10 MB.")

        os.makedirs(upload_dir, exist_ok=True)
        unique_name = f"{uuid.uuid4().hex}_{filename}"
        dest_path = os.path.join(upload_dir, unique_name)
        file_storage.save(dest_path)
        return msg_type, f"/matching/uploads/chat/{unique_name}"


matching_queue = MatchingQueueService()
presence_service = PresenceService()

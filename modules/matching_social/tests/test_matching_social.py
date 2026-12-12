"""Unit & API tests for modules/matching_social (KN-01-01 to KN-05-01)."""

from __future__ import annotations

import io
import os
import tempfile
import time
import unittest
from unittest.mock import patch

from flask import Flask
from werkzeug.datastructures import FileStorage

from modules.matching_social import init_matching_social
from modules.matching_social.models import _pair_ids
from modules.matching_social.services import (
    ChatContentService,
    MatchingQueueService,
    PresenceService,
    compute_compatibility_score,
)


def _make_learner(
    uid: int,
    level_order: int = 3,
    goal: str = "GOAL-01",
    age_group: str = "AGE-18-24",
    country: str = "VN",
    interests: list[str] | None = None,
    criteria: dict | None = None,
) -> dict:
    return {
        "ma_nguoi_dung": uid,
        "ten_hien_thi": f"User {uid}",
        "trinh_do_thu_tu": level_order,
        "ma_muc_tieu": goal,
        "ma_nhom_tuoi": age_group,
        "ma_quoc_gia": country,
        "interests": interests or ["TOP-01", "TOP-03"],
        "criteria": criteria or {},
    }


class CompatibilityAndQueueTests(unittest.TestCase):
    def test_pair_ids_orders_ascending(self):
        self.assertEqual(_pair_ids(10, 3), (3, 10))
        self.assertEqual(_pair_ids(2, 9), (2, 9))

    def test_compatibility_strict_vs_expanded(self):
        user_a = _make_learner(
            1,
            level_order=3,
            criteria={"topics": ["TOP-01"], "thu_tu_tu": 3, "thu_tu_den": 4, "age_groups": ["AGE-18-24"], "ma_quoc_gia": "VN"},
        )
        user_b = _make_learner(
            2,
            level_order=5,
            age_group="AGE-25-34",
            country="US",
            interests=["TOP-02"],
        )

        ok_strict, score_strict, _ = compute_compatibility_score(user_a, user_b, expanded_a=False, expanded_b=False)
        self.assertFalse(ok_strict)
        self.assertEqual(score_strict, 0.0)

        ok_expanded, score_expanded, topic = compute_compatibility_score(user_a, user_b, expanded_a=True, expanded_b=False)
        self.assertTrue(ok_expanded)
        self.assertGreater(score_expanded, 0.0)
        self.assertIsNotNone(topic)

    def test_queue_excludes_blocked_and_matches_compatible(self):
        queue = MatchingQueueService()
        profiles = {
            1: _make_learner(1, interests=["TOP-01"]),
            2: _make_learner(2, interests=["TOP-01"]),
            3: _make_learner(3, interests=["TOP-01"]),
        }
        exclusions = {
            1: {1, 2},  # User 1 blocked / Next-ed User 2
            2: {2},
            3: {3},
        }

        with patch("modules.matching_social.services.MatchingDataModel.is_user_restricted_from_matching", return_value=None), \
             patch("modules.matching_social.services.MatchingDataModel.get_learner_match_profile", side_effect=lambda uid: profiles[uid]), \
             patch("modules.matching_social.services.MatchingDataModel.get_excluded_partner_ids", side_effect=lambda uid, next_cooldown_minutes=30: exclusions[uid]), \
             patch("modules.matching_social.services.MatchingDataModel.create_matched_session", return_value=777) as mock_create, \
             patch("modules.matching_social.services.CatalogModel.get_param_int", return_value=60):

            res_1 = queue.start_search(1)
            self.assertEqual(res_1["status"], "searching")

            # User 2 must NOT pair with User 1 because User 1 excluded User 2
            res_2 = queue.start_search(2)
            self.assertEqual(res_2["status"], "searching")

            # User 3 pairs with User 1 (who waited longest & is compatible)
            res_3 = queue.start_search(3)
            self.assertEqual(res_3["status"], "matched")
            self.assertEqual(res_3["session_id"], 777)
            self.assertEqual(res_3["partner_id"], 1)
            mock_create.assert_called_once()

            # User 1 polling sees matched session too
            status_1 = queue.get_status(1)
            self.assertEqual(status_1["status"], "matched")
            self.assertEqual(status_1["session_id"], 777)

    def test_60s_expand_suggestion_and_expand_search(self):
        queue = MatchingQueueService()
        user_a = _make_learner(1, criteria={"topics": ["TOP-01"]})
        user_b = _make_learner(2, interests=["TOP-02"])

        with patch("modules.matching_social.services.MatchingDataModel.is_user_restricted_from_matching", return_value=None), \
             patch("modules.matching_social.services.MatchingDataModel.get_learner_match_profile", side_effect=lambda uid: user_a if uid == 1 else user_b), \
             patch("modules.matching_social.services.MatchingDataModel.get_excluded_partner_ids", side_effect=lambda uid, next_cooldown_minutes=30: {uid}), \
             patch("modules.matching_social.services.MatchingDataModel.create_matched_session", return_value=888), \
             patch("modules.matching_social.services.CatalogModel.get_param_int", return_value=60):

            queue.start_search(1)
            queue.start_search(2)

            # Simulate 61 seconds elapsed for User 1
            queue._waiting[1].joined_at = time.time() - 61
            status_1 = queue.get_status(1)
            self.assertEqual(status_1["status"], "searching")
            self.assertTrue(status_1["suggest_expand"])

            # Expanding criteria pairs User 1 and User 2
            expanded_res = queue.expand_search(1)
            self.assertEqual(expanded_res["status"], "matched")
            self.assertEqual(expanded_res["session_id"], 888)


class PresenceAndContentTests(unittest.TestCase):
    def test_presence_respects_privacy_setting(self):
        presence = PresenceService()
        presence.socket_connected(10)
        self.assertTrue(presence.is_online(10, allow_show_online=True))
        self.assertFalse(presence.is_online(10, allow_show_online=False))
        presence.socket_disconnected(10)

    def test_upload_validation_and_banned_keywords(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            bad_file = FileStorage(stream=io.BytesIO(b"MZ"), filename="malware.exe")
            with self.assertRaises(ValueError):
                ChatContentService.save_uploaded_file(bad_file, tmpdir)

            good_file = FileStorage(stream=io.BytesIO(b"fake-png-bytes"), filename="photo.png")
            msg_type, url = ChatContentService.save_uploaded_file(good_file, tmpdir)
            self.assertEqual(msg_type, "Ảnh")
            self.assertTrue(url.startswith("/matching/uploads/chat/"))
            self.assertTrue(any(f.endswith("_photo.png") for f in os.listdir(tmpdir)))

        with patch("modules.matching_social.services.CatalogModel.get_banned_keywords", return_value=["badword"]):
            self.assertEqual(ChatContentService.check_banned_keywords("This has BADWORD here"), "badword")
            self.assertIsNone(ChatContentService.check_banned_keywords("Hello friend!"))


class BlueprintRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.secret_key = "test-secret"
        init_matching_social(self.app)
        self.client = self.app.test_client()

    def test_api_requires_login(self):
        resp = self.client.get("/matching/api/criteria")
        self.assertEqual(resp.status_code, 401)
        self.assertFalse(resp.get_json()["ok"])

    def test_api_search_and_friend_request(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 1

        with patch(
            "modules.matching_social.routes.LearnerSearchModel.search_learners",
            return_value=[{"ma_nguoi_dung": 2, "ten_hien_thi": "Minh Anh", "cho_phep_hien_online": True, "relationship": "none"}],
        ):
            resp = self.client.get("/matching/api/learners/search?q=Minh")
            self.assertEqual(resp.status_code, 200)
            payload = resp.get_json()
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["learners"][0]["ma_nguoi_dung"], 2)

        with patch(
            "modules.matching_social.routes.FriendModel.send_friend_request",
            return_value={"ma_loi_moi": 5, "ma_nguoi_gui": 1, "ma_nguoi_nhan": 2, "trang_thai": "Chờ phản hồi"},
        ):
            resp = self.client.post("/matching/api/friends/request", json={"receiver_id": 2, "loi_nhan_ngan": "Hi!"})
            self.assertEqual(resp.status_code, 201)
            self.assertEqual(resp.get_json()["request"]["ma_loi_moi"], 5)


if __name__ == "__main__":
    unittest.main()

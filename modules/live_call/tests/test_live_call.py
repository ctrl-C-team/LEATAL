"""Unit & API tests for modules/live_call (TT-01-01 to TT-03-03)."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from flask import Flask

from modules.live_call import init_live_call
from modules.live_call.services import CallRuntimeManager, TempChatBufferService


class TempChatBufferTests(unittest.TestCase):
    def test_buffer_caps_at_50_messages_and_exports_sha256(self):
        buf = TempChatBufferService(max_messages=50, ttl_seconds=72 * 3600)
        for i in range(60):
            buf.add_message(101, 1, "Chinh", f"msg-{i}", now=1000.0 + i)

        msgs = buf.get_messages(101, now=1100.0)
        self.assertEqual(len(msgs), 50)
        self.assertEqual(msgs[0]["content"], "msg-10")
        self.assertEqual(msgs[-1]["content"], "msg-59")

        evidence = buf.export_evidence(101, now=1100.0)
        self.assertEqual(evidence["message_count"], 50)
        self.assertEqual(len(evidence["sha256"]), 64)

    def test_buffer_expires_after_72_hours(self):
        buf = TempChatBufferService(max_messages=50, ttl_seconds=72 * 3600)
        buf.add_message(202, 1, "Chinh", "hello", now=1000.0)
        self.assertEqual(len(buf.get_messages(202, now=1000.0 + 71 * 3600)), 1)
        self.assertEqual(len(buf.get_messages(202, now=1000.0 + 73 * 3600)), 0)

    def test_buffer_rejects_empty_message(self):
        buf = TempChatBufferService()
        with self.assertRaises(ValueError):
            buf.add_message(1, 1, "Chinh", "   ")


class CallRuntimeTests(unittest.TestCase):
    def test_direct_call_ring_timeout_30s(self):
        mgr = CallRuntimeManager()
        with patch("modules.live_call.services.LiveCallParamModel.get_param_int", return_value=30):
            mgr.register_direct_ring(501, caller_id=1, callee_id=2, now=100.0)
            self.assertFalse(mgr.check_ring_expired(501, now=129.0))
            self.assertTrue(mgr.check_ring_expired(501, now=130.0))

    def test_reconnect_window_15s(self):
        mgr = CallRuntimeManager()
        with patch("modules.live_call.services.LiveCallParamModel.get_param_int", return_value=15):
            mgr.user_joined(601, 1)
            mgr.user_joined(601, 2)
            mgr.user_disconnected(601, 2, now=500.0)
            self.assertFalse(mgr.is_reconnect_expired(601, 2, now=514.0))
            self.assertTrue(mgr.is_reconnect_expired(601, 2, now=515.0))

            rejoin = mgr.user_joined(601, 2)
            self.assertTrue(rejoin["reconnected"])
            self.assertFalse(mgr.is_reconnect_expired(601, 2, now=600.0))


class LiveCallBlueprintTests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.secret_key = "test-secret"
        init_live_call(self.app)
        self.client = self.app.test_client()

    def test_api_requires_login(self):
        res = self.client.post("/call/api/direct", json={"friend_id": 2})
        self.assertEqual(res.status_code, 401)

    def test_next_rejected_for_direct_friend_call(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 1

        fake_session = {
            "ma_phien": 900,
            "loai_phien": "Gọi bạn bè",
            "viewer_participant": {"ma_nguoi_dung": 1},
        }
        with patch("modules.live_call.routes.LiveCallSessionModel.get_session", return_value=fake_session):
            res = self.client.post("/call/api/sessions/900/next")
            self.assertEqual(res.status_code, 400)
            self.assertFalse(res.get_json()["ok"])

    def test_next_allowed_for_matched_call(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 1

        fake_session = {
            "ma_phien": 901,
            "loai_phien": "Ghép cặp",
            "viewer_participant": {"ma_nguoi_dung": 1},
        }
        fake_finished = {
            "ma_phien": 901,
            "loai_phien": "Ghép cặp",
            "trang_thai": "Đã kết thúc",
            "ly_do_ket_thuc": "Next",
            "duration_seconds": 42.0,
            "is_valid_session": True,
        }
        with patch("modules.live_call.routes.LiveCallSessionModel.get_session", return_value=fake_session), \
             patch("modules.live_call.routes.LiveCallSessionModel.finish_session", return_value=fake_finished):
            res = self.client.post("/call/api/sessions/901/next")
            self.assertEqual(res.status_code, 200)
            data = res.get_json()
            self.assertTrue(data["ok"])
            self.assertEqual(data["post_call_seconds"], 60)

    def test_temp_chat_and_feature_logging(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = 1

        with patch("modules.live_call.routes.LiveCallSessionModel.is_participant", return_value=True), \
             patch("modules.live_call.routes.LiveCallSessionModel.get_user_basic", return_value={"ma_nguoi_dung": 1, "ten_hien_thi": "Chinh"}), \
             patch("modules.live_call.routes.LiveCallSessionModel.log_feature_event") as mock_log:
            res = self.client.post("/call/api/sessions/902/chat", json={"content": "Nice to meet you!"})
            self.assertEqual(res.status_code, 201)
            self.assertTrue(res.get_json()["ok"])

            res_feat = self.client.post("/call/api/sessions/902/feature", json={"feature": "screen_share", "detail": "start"})
            self.assertEqual(res_feat.status_code, 200)
            self.assertTrue(mock_log.called)

            res_ev = self.client.get("/call/api/sessions/902/chat/evidence")
            self.assertEqual(res_ev.status_code, 200)
            self.assertEqual(res_ev.get_json()["evidence"]["message_count"], 1)


if __name__ == "__main__":
    unittest.main()

"""Unit & API tests for modules/analytics (TKE-01-01 to TKE-04-01)."""

from __future__ import annotations

import unittest
from datetime import datetime
from unittest.mock import patch

from flask import Flask

from modules.analytics import init_analytics
from modules.analytics.services import AnalyticsService, parse_date_window


class AnalyticsServiceTests(unittest.TestCase):
    def test_parse_date_window_rejects_inverted_range(self):
        with self.assertRaises(ValueError):
            parse_date_window("2026-12-15", "2026-12-10")

    def test_matching_ratios_and_valid_session_rate(self):
        fake_raw = {
            "min_valid_seconds": 10,
            "summary": {
                "total_sessions": 20,
                "matched_sessions": 15,
                "direct_friend_sessions": 5,
                "connected_sessions": 16,
                "missed_or_failed_sessions": 4,
                "valid_sessions": 12,
                "avg_valid_duration_seconds": 185.5,
                "total_valid_duration_seconds": 2226.0,
            },
            "by_topic": [],
        }
        with patch("modules.analytics.services.AnalyticsModel.get_matching_and_duration", return_value=fake_raw):
            res = AnalyticsService.get_matching(datetime(2026, 12, 1), datetime(2026, 12, 11))
            self.assertEqual(res["summary"]["connection_rate_pct"], 80.0)
            self.assertEqual(res["summary"]["valid_session_rate_pct"], 75.0)

    def test_churn_and_retention_calculation(self):
        fake_churn = {
            "prev_active_users": 50,
            "curr_active_users": 40,
            "churned_users": 15,
            "dormant_users": 8,
        }
        with patch("modules.analytics.services.AnalyticsModel.get_churn_and_dormant", return_value=fake_churn):
            res = AnalyticsService.get_churn(datetime(2026, 12, 1), datetime(2026, 12, 11), dormant_days=30)
            self.assertEqual(res["churn_rate_pct"], 30.0)
            self.assertEqual(res["retention_rate_pct"], 70.0)
            self.assertEqual(res["dormant_users"], 8)

    def test_deletion_funnel_recovery_rate(self):
        fake_del = {
            "requested_in_period": 10,
            "currently_pending_delete": 4,
            "permanently_deleted": 3,
            "event_requests": 10,
            "recovered_within_90d": 3,
            "by_reason": [{"reason": "Không còn nhu cầu", "count": 6}],
        }
        with patch("modules.analytics.services.AnalyticsModel.get_deletion_funnel", return_value=fake_del):
            res = AnalyticsService.get_deletion(datetime(2026, 12, 1), datetime(2026, 12, 11))
            self.assertEqual(res["total_requests"], 10)
            self.assertEqual(res["recovery_rate_pct"], 30.0)


class AnalyticsBlueprintTests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.secret_key = "test-secret"
        init_analytics(self.app)
        self.client = self.app.test_client()

    def test_requires_analyst_or_super_admin(self):
        res = self.client.get("/analytics/api/overview")
        self.assertEqual(res.status_code, 403)

    def test_allows_mod07_analyst(self):
        with self.client.session_transaction() as sess:
            sess["admin_modules"] = ["MOD-07"]

        with patch("modules.analytics.routes.AnalyticsService.get_full_overview", return_value={"period": {}}):
            res = self.client.get("/analytics/api/overview")
            self.assertEqual(res.status_code, 200)
            self.assertTrue(res.get_json()["ok"])


if __name__ == "__main__":
    unittest.main()

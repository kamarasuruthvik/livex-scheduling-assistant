"""Mocked tests for CalComClient. No network, no real key."""
import json
import unittest
from unittest.mock import MagicMock, patch

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.cal_client import CalComClient


def _fake_response(payload):
    resp = MagicMock()
    resp.read.return_value = json.dumps(payload).encode()
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


class TestCalComClient(unittest.TestCase):
    def setUp(self):
        self.client = CalComClient("cal_test_123", event_type_id=7)

    def test_sends_api_version_header(self):
        # /event-types only answers on 2024-06-14; the bookings
        # version (2024-08-13) returns 404 there. Verified live
        # against api.cal.com on Dec 12, 2026.
        with patch("app.cal_client.urllib.request.urlopen",
                   return_value=_fake_response({"data": []})) as urlopen:
            self.client.list_event_types()
            req = urlopen.call_args[0][0]
            self.assertEqual(req.get_header("Cal-api-version"), "2024-06-14")
            self.assertEqual(req.get_header("Authorization"), "Bearer cal_test_123")

    def test_slots_uses_2024_09_04_contract(self):
        # /slots is versioned separately: 2024-09-04 header and
        # start/end params (not startTime/endTime).
        with patch("app.cal_client.urllib.request.urlopen",
                   return_value=_fake_response({"data": {}})) as urlopen:
            self.client.get_slots(7, "2026-12-13T00:00:00Z",
                                  "2026-12-14T00:00:00Z", "America/New_York")
            req = urlopen.call_args[0][0]
            self.assertEqual(req.get_header("Cal-api-version"), "2024-09-04")
            self.assertIn("start=2026-12-13", req.full_url)
            self.assertIn("end=2026-12-14", req.full_url)
            self.assertNotIn("startTime", req.full_url)

    def test_cancel_posts_reason(self):
        with patch("app.cal_client.urllib.request.urlopen",
                   return_value=_fake_response({"status": "success"})) as urlopen:
            self.client.cancel_booking("abc-uid", "no longer needed")
            req = urlopen.call_args[0][0]
            self.assertIn("abc-uid/cancel", req.full_url)
            self.assertEqual(json.loads(req.data)["cancellationReason"],
                             "no longer needed")

    def test_reschedule_posts_new_start(self):
        with patch("app.cal_client.urllib.request.urlopen",
                   return_value=_fake_response({"status": "success"})) as urlopen:
            self.client.reschedule_booking("abc-uid", "2026-12-11T18:00:00Z")
            req = urlopen.call_args[0][0]
            self.assertIn("abc-uid/reschedule", req.full_url)
            self.assertEqual(json.loads(req.data)["start"],
                             "2026-12-11T18:00:00Z")


if __name__ == "__main__":
    unittest.main()

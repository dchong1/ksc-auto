"""Unit tests for ksc_launcher helpers (no Chrome required)."""

from __future__ import annotations

import sys
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import ksc_launcher as launcher  # noqa: E402


class BookingSchedule(unittest.TestCase):
    HKT = ZoneInfo("Asia/Hong_Kong")

    def test_rush_before_morning_open(self):
        at = datetime(2026, 3, 2, 9, 27, tzinfo=self.HKT)
        self.assertTrue(launcher.in_booking_rush_window(at))

    def test_not_rush_mid_morning(self):
        at = datetime(2026, 3, 2, 11, 0, tzinfo=self.HKT)
        self.assertFalse(launcher.in_booking_rush_window(at))

    def test_rush_before_evening_open(self):
        at = datetime(2026, 3, 2, 16, 58, tzinfo=self.HKT)
        self.assertTrue(launcher.in_booking_rush_window(at))

    def test_next_open_after_morning(self):
        at = datetime(2026, 3, 2, 10, 30, tzinfo=self.HKT)
        nxt = launcher.next_booking_open(at)
        self.assertEqual(nxt.hour, 17)
        self.assertEqual(nxt.minute, 0)

    def test_rush_start_before_open(self):
        open_dt = datetime(2026, 3, 2, 17, 0, tzinfo=self.HKT)
        start = launcher.rush_start_before(open_dt)
        self.assertEqual(start.hour, 16)
        self.assertEqual(start.minute, 55)


class ChromeProfile(unittest.TestCase):
    def test_matches_profile_name_or_account(self):
        cache = {
            "Default": {"name": "Work", "user_name": "work@example.com"},
            "Profile 2": {"name": "dennis.kschong", "user_name": "dennis.kschong@gmail.com"},
        }
        self.assertEqual(launcher.match_chrome_profile(cache, "dennis.kschong"), "Profile 2")
        self.assertEqual(
            launcher.match_chrome_profile(cache, "dennis.kschong@gmail.com"),
            "Profile 2",
        )

    def test_no_match_when_ambiguous(self):
        cache = {
            "Default": {"name": "dennis.kschong"},
            "Profile 1": {"user_name": "dennis.kschong@gmail.com"},
        }
        self.assertIsNone(launcher.match_chrome_profile(cache, "dennis.kschong"))


class TimedScripts(unittest.TestCase):
    def test_timed_scripts_wait_then_open_the_extension_profile(self):
        for name in (
            "Start_KSC_Queue_At_930am.command",
            "Start_KSC_Queue_At_5pm.command",
        ):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertIn("--wait-for-open", text)
            self.assertIn("caffeinate", text)
            self.assertIn("dennis.kschong", text)
            self.assertNotIn("--patchright", text)
            self.assertNotIn("--native", text)
            self.assertNotIn(".venv", text)

    def test_plain_script_needs_no_venv_or_env_file(self):
        text = (ROOT / "Start_KSC_Queue.command").read_text(encoding="utf-8")
        self.assertNotIn(".venv", text)
        self.assertNotIn(".env", text)


class QueueReport(unittest.TestCase):
    def test_queue_page_delay_from_open(self):
        import ksc_queue_log as queue_log

        hkt = ZoneInfo("Asia/Hong_Kong")
        open_ms = int(datetime(2026, 12, 1, 9, 30, tzinfo=hkt).timestamp() * 1000)
        text = queue_log.render_report(
            [
                {"at_ms": open_ms + 180, "event": "new-booking-click", "attempt": 1},
                {
                    "at_ms": open_ms + 4100,
                    "event": "queue-page",
                    "url": "https://queue.noq.com.hk/wait",
                },
            ]
        )
        self.assertEqual(queue_log.slot_for(open_ms + 180).hour, 9)
        self.assertIn("+0.180s", text)
        self.assertIn("+4.100s", text)
        self.assertIn("reached the queuing page", text)


if __name__ == "__main__":
    unittest.main()

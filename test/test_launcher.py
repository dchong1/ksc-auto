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


class HostGuards(unittest.TestCase):
    def test_allowed_booking_host(self):
        self.assertTrue(launcher.is_allowed_host("booking.kscgolf.org.hk"))
        self.assertTrue(launcher.is_allowed_host("booking.kscgolf.org.hk."))
        self.assertFalse(launcher.is_allowed_host("www.booking.kscgolf.org.hk"))

    def test_blocked_noq_hosts(self):
        for host in (
            "noq.hk",
            "wait.noq.hk",
            "noq.com.hk",
            "queue.noq.com.hk",
        ):
            self.assertTrue(launcher.is_blocked_host(host))
        self.assertFalse(launcher.is_blocked_host("booking.kscgolf.org.hk"))
        self.assertFalse(launcher.is_blocked_host("noq.com.hk.evil.com"))

    def test_login_route(self):
        self.assertTrue(launcher.is_login_route("/login"))
        self.assertTrue(launcher.is_login_route("/login/"))
        self.assertFalse(launcher.is_login_route("/members"))


class CloudflareErrors(unittest.TestCase):
    def test_detect_522(self):
        text = "Error 522\nRay ID:\nConnection timed out"
        self.assertTrue(launcher.is_cloudflare_origin_error(text))

    def test_ignore_login_page(self):
        self.assertFalse(launcher.is_cloudflare_origin_error("Email / KSC ID Password"))


class QueueParsing(unittest.TestCase):
    def test_parse_position(self):
        text = "Welcome\nNumber of user in queue ahead of you:  42\n"
        self.assertEqual(launcher.parse_queue_position(text), 42)

    def test_parse_missing(self):
        self.assertIsNone(launcher.parse_queue_position("still waiting"))

    def test_case_insensitive_label(self):
        self.assertEqual(
            launcher.parse_queue_position("number of user in queue ahead of you: 3"),
            3,
        )


class PollCadence(unittest.TestCase):
    def test_fast_when_noq(self):
        self.assertTrue(launcher.use_fast_queue_poll(True, False, False, False))

    def test_slow_idle_login(self):
        self.assertFalse(launcher.use_fast_queue_poll(False, False, False, False))

    def test_fast_after_queue_number(self):
        self.assertTrue(launcher.use_fast_queue_poll(False, True, False, False))

    def test_fast_during_rush_window(self):
        self.assertTrue(launcher.use_fast_queue_poll(False, False, False, True))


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

    def test_seconds_since_evening_open(self):
        at = datetime(2026, 3, 2, 17, 2, 30, tzinfo=self.HKT)
        self.assertAlmostEqual(launcher.seconds_since_booking_open(at), 150.0)

    def test_rush_start_before_open(self):
        open_dt = datetime(2026, 3, 2, 17, 0, tzinfo=self.HKT)
        start = launcher.rush_start_before(open_dt)
        self.assertEqual(start.hour, 16)
        self.assertEqual(start.minute, 55)


class WinnerAndGrace(unittest.TestCase):
    def test_lowest_wins(self):
        self.assertEqual(launcher.choose_winner_index([12, 5, 9]), 1)

    def test_tie_leftmost(self):
        self.assertEqual(launcher.choose_winner_index([7, 7, 7]), 0)

    def test_all_none(self):
        self.assertIsNone(launcher.choose_winner_index([None, None, None]))

    def test_grace_all_numeric(self):
        now = 100.0
        self.assertTrue(
            launcher.queue_decision_ready([1, 2, 3], None, now),
        )

    def test_grace_before_timeout(self):
        now = 100.0
        started = 50.0
        self.assertFalse(
            launcher.queue_decision_ready([1, None, None], started, now),
        )

    def test_grace_after_timeout(self):
        now = 120.0
        started = 50.0
        self.assertTrue(
            launcher.queue_decision_ready([1, None, None], started, now),
        )


class WindowLayout(unittest.TestCase):
    def test_three_columns(self):
        layouts = launcher.window_layout(3)
        self.assertEqual(len(layouts), 3)
        widths = [w for _, _, w, _ in layouts]
        self.assertEqual(widths[0], widths[1])
        self.assertLess(layouts[0][0], layouts[1][0])
        self.assertLess(layouts[1][0], layouts[2][0])


if __name__ == "__main__":
    unittest.main()
#!/usr/bin/env python3
"""Open the KSC booking site in the user's Chrome profile for each release.

The dennis.kschong profile has the KSC Auto Login extension. The extension
fills /login and clicks New Booking at 9:30 AM and 5:00 PM HKT. This script
only waits for the release window and opens the site there.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from datetime import date, datetime, time as dt_time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

BOOKING_URL = "https://booking.kscgolf.org.hk"
CHROME_BINARY = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
CHROME_LOCAL_STATE = Path.home() / "Library/Application Support/Google/Chrome/Local State"
DEFAULT_CHROME_PROFILE = "dennis.kschong"

HKT = ZoneInfo("Asia/Hong_Kong")
# KSC releases tee times at these times (Hong Kong). NoQ is common right here.
BOOKING_OPENS_HKT = (dt_time(9, 30), dt_time(17, 0))
RUSH_LEAD_MINUTES = 5
RUSH_TAIL_MINUTES = 45

REPO_ROOT = Path(__file__).resolve().parent
SUMMARY_JSON = REPO_ROOT / "ksc-run-summary.json"
SUMMARY_TXT = REPO_ROOT / "ksc-run-summary.txt"


@dataclass
class RunSummary:
    run_started_hkt: str = ""
    chrome_opened_hkt: str | None = None


def hkt_iso(now: datetime | None = None) -> str:
    return (now or now_hkt()).isoformat()


def persist_summary(summary: RunSummary) -> None:
    try:
        SUMMARY_JSON.write_text(json.dumps(asdict(summary), indent=2), encoding="utf-8")
    except OSError:
        pass
    lines = [
        "KSC run summary (auto-updated)",
        f"Run started:   {summary.run_started_hkt}",
        f"Chrome opened: {summary.chrome_opened_hkt or '—'}",
        "",
        "Queue timings: python3 ksc_queue_log.py --report",
    ]
    try:
        SUMMARY_TXT.write_text("\n".join(lines), encoding="utf-8")
    except OSError:
        pass


def now_hkt() -> datetime:
    return datetime.now(HKT)


def rush_window_bounds(day: date, open_time: dt_time) -> tuple[datetime, datetime]:
    open_dt = datetime.combine(day, open_time, tzinfo=HKT)
    return (
        open_dt - timedelta(minutes=RUSH_LEAD_MINUTES),
        open_dt + timedelta(minutes=RUSH_TAIL_MINUTES),
    )


def in_booking_rush_window(now: datetime | None = None) -> bool:
    """True from 5 minutes before until 45 minutes after 09:30 or 17:00 HKT."""
    now = now or now_hkt()
    for open_time in BOOKING_OPENS_HKT:
        start, end = rush_window_bounds(now.date(), open_time)
        if start <= now <= end:
            return True
    return False


def next_booking_open(now: datetime | None = None) -> datetime:
    now = now or now_hkt()
    upcoming: list[datetime] = []
    for day_offset in (0, 1):
        day = (now + timedelta(days=day_offset)).date()
        for open_time in BOOKING_OPENS_HKT:
            open_dt = datetime.combine(day, open_time, tzinfo=HKT)
            if open_dt > now:
                upcoming.append(open_dt)
    if not upcoming:
        day_after = (now + timedelta(days=1)).date()
        return datetime.combine(day_after, BOOKING_OPENS_HKT[0], tzinfo=HKT)
    return min(upcoming)


def minutes_until(target: datetime, now: datetime | None = None) -> float:
    now = now or now_hkt()
    return max(0.0, (target - now).total_seconds() / 60.0)


def rush_start_before(open_dt: datetime) -> datetime:
    return open_dt - timedelta(minutes=RUSH_LEAD_MINUTES)


def wait_until_rush_start() -> None:
    """Sleep until a few minutes before the next 9:30 / 17:00 HKT open (no Chrome yet)."""
    announced = False
    while True:
        now = now_hkt()
        if in_booking_rush_window(now):
            print(
                f"Rush window active ({now.strftime('%H:%M')} HKT). Opening Chrome now.",
                flush=True,
            )
            return
        nxt = next_booking_open(now)
        start = rush_start_before(nxt)
        if now >= start:
            print(
                f"Opening Chrome for the {nxt.strftime('%H:%M')} HKT booking open.",
                flush=True,
            )
            return
        secs = (start - now).total_seconds()
        if not announced:
            print(
                f"Scheduled: open Chrome at {start.strftime('%a %H:%M')} HKT "
                f"(~{secs / 60:.0f} min before {nxt.strftime('%H:%M')} open).",
                flush=True,
            )
            print("Keep this Mac awake (caffeinate). Do not close this terminal.", flush=True)
            announced = True
        chunk = min(max(secs, 1), 300)
        time.sleep(chunk)


def profile_match_fields(directory: str, meta: dict) -> list[str]:
    fields = [directory.strip().lower()]
    for key in ("name", "gaia_name", "user_name"):
        value = meta.get(key)
        if isinstance(value, str) and value.strip():
            fields.append(value.strip().lower())
    user_name = meta.get("user_name")
    if isinstance(user_name, str) and "@" in user_name:
        fields.append(user_name.split("@", 1)[0].strip().lower())
    return fields


def match_chrome_profile(info_cache: dict, hint: str) -> str | None:
    """Return the Chrome profile directory whose name or account matches hint."""
    needle = hint.strip().lower()
    if not needle or not isinstance(info_cache, dict):
        return None
    exact: list[str] = []
    partial: list[str] = []
    for directory, meta in info_cache.items():
        if not isinstance(meta, dict):
            continue
        fields = profile_match_fields(str(directory), meta)
        if needle in fields:
            exact.append(str(directory))
        elif any(needle in field for field in fields):
            partial.append(str(directory))
    if len(exact) == 1:
        return exact[0]
    if len(exact) > 1:
        return None
    if len(partial) == 1:
        return partial[0]
    return None


def chrome_profile_directory(hint: str | None = None) -> tuple[str, str] | None:
    """Resolve the Chrome profile directory, or None when macOS hides the profile list."""
    explicit = os.environ.get("KSC_CHROME_PROFILE_DIR", "").strip()
    hint = (hint or os.environ.get("KSC_CHROME_PROFILE", DEFAULT_CHROME_PROFILE)).strip()
    if explicit:
        return hint or explicit, explicit
    try:
        data = json.loads(CHROME_LOCAL_STATE.read_text(encoding="utf-8"))
    except OSError:
        return None
    info = data.get("profile", {}).get("info_cache", {})
    directory = match_chrome_profile(info if isinstance(info, dict) else {}, hint)
    if not directory:
        return None
    return hint, directory


def open_chrome_profile(url: str, profile_directory: str) -> None:
    if not Path(CHROME_BINARY).is_file():
        print(f"Google Chrome not found at {CHROME_BINARY}", file=sys.stderr)
        sys.exit(1)
    subprocess.Popen(
        [CHROME_BINARY, f"--profile-directory={profile_directory}", url],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def open_front_chrome(url: str) -> None:
    """Open url in the Chrome already on screen. Does not read the profile folder."""
    subprocess.run(["open", "-a", "Google Chrome", url], check=False)


def open_extension_chrome(url: str) -> str:
    """Open url where the extension can run. Returns a short description of the target."""
    resolved = chrome_profile_directory()
    if resolved:
        hint, directory = resolved
        open_chrome_profile(url, directory)
        return f"Chrome profile {hint} ({directory})"
    open_front_chrome(url)
    return "the Chrome window already open"


def run(wait_first: bool) -> None:
    """Open booking in the user's Chrome; the extension logs in on /login."""
    if wait_first:
        wait_until_rush_start()
    summary = RunSummary(run_started_hkt=hkt_iso())
    persist_summary(summary)
    target = open_extension_chrome(BOOKING_URL)
    print(f"Opening {BOOKING_URL} in {target} …", flush=True)
    print(
        "This uses your normal Chrome, where the KSC Auto Login extension is installed.",
        flush=True,
    )
    summary.chrome_opened_hkt = hkt_iso()
    persist_summary(summary)
    print(
        "Opened. Stay signed in on this tab. At 9:30 and 17:00 the extension clicks New Booking, which enters NoQ. "
        "Quit Chrome and open it again after an extension update, or that click is the previous version.",
        flush=True,
    )

    now = now_hkt()
    tail_end: datetime | None = None
    for open_time in BOOKING_OPENS_HKT:
        open_dt = datetime.combine(now.date(), open_time, tzinfo=HKT)
        end = open_dt + timedelta(minutes=RUSH_TAIL_MINUTES)
        if now <= end:
            tail_end = end
            break
    if tail_end:
        mins = (tail_end - now).total_seconds() / 60
        print(f"Holding this session until {tail_end.strftime('%H:%M')} HKT (~{mins:.0f} min).", flush=True)
        while now_hkt() < tail_end:
            time.sleep(30)
    else:
        print("Press Ctrl+C to exit.", flush=True)
        while True:
            time.sleep(3600)


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(
        description="Open the KSC booking site in your Chrome profile, optionally waiting for the next 9:30 AM / 5:00 PM HKT release.",
    )
    parser.add_argument(
        "--wait-for-open",
        action="store_true",
        help="Sleep until 5 minutes before the next 9:30 or 17:00 HKT open, then open Chrome.",
    )
    args = parser.parse_args()
    run(args.wait_for_open)


if __name__ == "__main__":
    main()

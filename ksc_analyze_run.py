#!/usr/bin/env python3
"""Print a hindsight report from ksc-run-summary.json and/or ksc-launcher.log."""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parent
SUMMARY_JSON = REPO_ROOT / "ksc-run-summary.json"
SUMMARY_TXT = REPO_ROOT / "ksc-run-summary.txt"
LOG_PATH = REPO_ROOT / "ksc-launcher.log"
HKT = ZoneInfo("Asia/Hong_Kong")

QUEUE_LINE = re.compile(
    r"\[(\d{2}:\d{2}:\d{2})\]\s*Queue:\s*(.+)",
)
POS_PART = re.compile(r"W(\d+)=(\d+)")
WINNER_LINE = re.compile(
    r"Winner:\s*Window\s*(\d+)\s*\(queue\s*(\d+)\)",
    re.IGNORECASE,
)
SESSION_START = re.compile(r"^===== (.+) Start_KSC", re.MULTILINE)
WINDOW_OPEN = re.compile(r"Window (\d+): opening", re.MULTILINE)


def parse_hkt_today(time_hms: str, ref: datetime | None = None) -> datetime | None:
    ref = ref or datetime.now(HKT)
    try:
        h, m, s = (int(x) for x in time_hms.split(":"))
        return ref.replace(hour=h, minute=m, second=s, microsecond=0)
    except (ValueError, TypeError):
        return None


def fmt_delta(a: datetime | None, b: datetime | None) -> str:
    if not a or not b:
        return "—"
    secs = (b - a).total_seconds()
    if secs < 0:
        return "—"
    if secs < 60:
        return f"{secs:.1f}s"
    return f"{secs / 60:.1f} min ({secs:.0f}s)"


def analyze_log(text: str, ref: datetime) -> dict:
    data: dict = {
        "sessions": [],
        "queue_samples": [],
        "winner": None,
        "login_submitted": False,
        "booking_ready": False,
        "booking_url": None,
        "no_queue_fallback": "NoQ queue numbers not seen" in text,
    }
    for m in SESSION_START.finditer(text):
        data["sessions"].append(m.group(1).strip())

    last_positions: dict[int, int] = {}
    for m in QUEUE_LINE.finditer(text):
        ts = parse_hkt_today(m.group(1), ref)
        parts = m.group(2)
        for pm in POS_PART.finditer(parts):
            w, pos = int(pm.group(1)), int(pm.group(2))
            last_positions[w] = pos
        if last_positions and ts:
            data["queue_samples"].append(
                {"at_hkt": ts.isoformat(), "positions": dict(last_positions)}
            )

    wm = WINNER_LINE.search(text)
    if wm:
        data["winner"] = {"window": int(wm.group(1)), "queue": int(wm.group(2))}

    if "Login submitted" in text:
        data["login_submitted"] = True
    if "Booking ready at" in text:
        data["booking_ready"] = True
        url_m = re.search(r"Booking ready at (\S+)", text)
        if url_m:
            data["booking_url"] = url_m.group(1).rstrip("—")

    opens = list(WINDOW_OPEN.finditer(text))
    data["chrome_windows_opened"] = len(opens)
    return data


def load_json_summary() -> dict | None:
    if not SUMMARY_JSON.exists():
        return None
    try:
        return json.loads(SUMMARY_JSON.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def render_report() -> str:
    ref = datetime.now(HKT)
    lines: list[str] = [
        "=" * 60,
        "KSC run hindsight report",
        f"Generated: {ref.strftime('%a %Y-%m-%d %H:%M:%S')} HKT",
        "=" * 60,
        "",
    ]

    summary = load_json_summary()
    if summary:
        lines.append("(from ksc-run-summary.json)")
        lines.append(f"  Run started:     {summary.get('run_started_hkt', '—')}")
        lines.append(f"  Chrome opened:   {summary.get('chrome_opened_hkt', '—')}")
        lines.append(f"  First queue #s:  {summary.get('first_queue_by_window', {})}")
        lines.append(f"  First queue at:  {summary.get('first_queue_hkt', '—')}")
        lines.append(f"  Winner decided:  {summary.get('winner_decided_hkt', '—')}")
        lines.append(
            f"  Best queue:      W{summary.get('winner_window', '?')} "
            f"= {summary.get('winner_queue', '—')} "
            f"(all at decision: {summary.get('all_positions_at_win', [])})"
        )
        if summary.get("no_queue_fallback"):
            lines.append("  Note:            No numeric NoQ — used first-login fallback")
        lines.append(f"  Login submitted: {summary.get('login_submitted_hkt', '—')}")
        lines.append(f"  Booking ready:   {summary.get('booking_ready_hkt', '—')}")
        lines.append(f"  Booking URL:     {summary.get('booking_url', '—')}")
        lines.append("")
        lines.append("  Timing:")
        lines.append(
            f"    Chrome → first queue #:  {summary.get('sec_chrome_to_first_queue', '—')}s"
        )
        lines.append(
            f"    First queue → winner:    {summary.get('sec_first_queue_to_winner', '—')}s"
        )
        lines.append(
            f"    Winner → login submit:   {summary.get('sec_winner_to_login', '—')}s"
        )
        lines.append(
            f"    Chrome → booking ready:  {summary.get('sec_chrome_to_booking', '—')}s"
        )
        lines.append("")

    if LOG_PATH.exists():
        log = LOG_PATH.read_text(encoding="utf-8", errors="replace")
        parsed = analyze_log(log, ref)
        lines.append("(from ksc-launcher.log)")
        if parsed["sessions"]:
            lines.append(f"  Log sessions:    {len(parsed['sessions'])} (latest: {parsed['sessions'][-1]})")
        if parsed["queue_samples"]:
            best = min(
                (
                    min(s["positions"].values())
                    for s in parsed["queue_samples"]
                    if s["positions"]
                ),
                default=None,
            )
            lines.append(f"  Lowest queue seen in log: {best}")
            last = parsed["queue_samples"][-1]
            lines.append(f"  Last queue snapshot: {last['positions']}")
        else:
            lines.append("  No queue numbers in log yet (run may still be waiting or off-hours).")
        if parsed["winner"]:
            lines.append(
                f"  Log winner:      Window {parsed['winner']['window']}, "
                f"queue {parsed['winner']['queue']}"
            )
        lines.append(f"  Login submitted: {parsed['login_submitted']}")
        lines.append(f"  Booking ready:   {parsed['booking_ready']}")
        if parsed["booking_url"]:
            lines.append(f"  Booking URL:     {parsed['booking_url']}")
        if parsed["no_queue_fallback"]:
            lines.append("  NoQ fallback:    site skipped numeric queue")
        lines.append("")
    else:
        lines.append("No ksc-launcher.log found.")
        lines.append("")

    if SUMMARY_TXT.exists():
        lines.append("--- ksc-run-summary.txt ---")
        lines.append(SUMMARY_TXT.read_text(encoding="utf-8").rstrip())
        lines.append("")

    lines.append("Re-run anytime:  python ksc_analyze_run.py")
    return "\n".join(lines)


def main() -> None:
    report = render_report()
    print(report)
    out = REPO_ROOT / "ksc-run-report.txt"
    out.write_text(report, encoding="utf-8")
    print(f"\nWrote {out}")


if __name__ == "__main__":
    main()
#!/usr/bin/env python3
"""Print a hindsight report from ksc-run-summary.json, ksc-run-summary.txt, and ksc-launcher.log."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parent
SUMMARY_JSON = REPO_ROOT / "ksc-run-summary.json"
SUMMARY_TXT = REPO_ROOT / "ksc-run-summary.txt"
LOG_PATH = REPO_ROOT / "ksc-launcher.log"
HKT = ZoneInfo("Asia/Hong_Kong")

SESSION_START = re.compile(r"^===== (.+) Start_KSC", re.MULTILINE)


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
        lines.append(f"  Run started:   {summary.get('run_started_hkt', '—')}")
        lines.append(f"  Chrome opened: {summary.get('chrome_opened_hkt', '—')}")
        lines.append("")

    if LOG_PATH.exists():
        log = LOG_PATH.read_text(encoding="utf-8", errors="replace")
        sessions = [m.group(1).strip() for m in SESSION_START.finditer(log)]
        lines.append("(from ksc-launcher.log)")
        if sessions:
            lines.append(f"  Log sessions: {len(sessions)} (latest: {sessions[-1]})")
        else:
            lines.append("  No Start_KSC sessions found.")
        lines.append("")
    else:
        lines.append("No ksc-launcher.log found.")
        lines.append("")

    if SUMMARY_TXT.exists():
        lines.append("--- ksc-run-summary.txt ---")
        lines.append(SUMMARY_TXT.read_text(encoding="utf-8").rstrip())
        lines.append("")

    lines.append("Queue timings: python3 ksc_queue_log.py --report")
    return "\n".join(lines)


def main() -> None:
    report = render_report()
    print(report)
    out = REPO_ROOT / "ksc-run-report.txt"
    out.write_text(report, encoding="utf-8")
    print(f"\nWrote {out}")


if __name__ == "__main__":
    main()

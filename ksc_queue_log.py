#!/usr/bin/env python3
"""Record when New Booking is clicked and when the NoQ page opens.

The extension POSTs JSON to 127.0.0.1:8765/log. This process appends
ksc-queue-log.jsonl and refreshes ksc-queue-report.txt.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
LOG_PATH = ROOT / "ksc-queue-log.jsonl"
REPORT_PATH = ROOT / "ksc-queue-report.txt"
HKT = ZoneInfo("Asia/Hong_Kong")
OPENS = ((9, 30), (17, 0))


def hkt_dt(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, HKT)


def slot_for(ms: int) -> datetime | None:
    """Official open this event belongs to, if it falls in the rush window around it."""
    moment = hkt_dt(ms)
    candidates: list[datetime] = []
    for day_offset in (-1, 0, 1):
        day = (moment + timedelta(days=day_offset)).date()
        for hour, minute in OPENS:
            candidates.append(datetime(day.year, day.month, day.day, hour, minute, tzinfo=HKT))
    windowed = [
        open_at
        for open_at in candidates
        if timedelta(minutes=-2) <= (moment - open_at) <= timedelta(minutes=15)
    ]
    if not windowed:
        return None
    return min(windowed, key=lambda open_at: abs((moment - open_at).total_seconds()))


def load_events() -> list[dict]:
    if not LOG_PATH.exists():
        return []
    events: list[dict] = []
    for line in LOG_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict) and isinstance(item.get("at_ms"), (int, float)):
            events.append(item)
    return events


def _fmt(ms: int | None) -> str:
    if ms is None:
        return "—"
    return hkt_dt(int(ms)).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


def _delta(start_ms: int, event_ms: int | None) -> str:
    if event_ms is None:
        return "—"
    seconds = (event_ms - start_ms) / 1000
    return f"{seconds:+.3f}s"


def render_report(events: list[dict] | None = None) -> str:
    events = load_events() if events is None else events
    groups: dict[datetime, list[dict]] = {}
    for event in events:
        slot = slot_for(int(event["at_ms"]))
        if slot is None:
            continue
        groups.setdefault(slot, []).append(event)

    lines = [
        "KSC queue effectiveness",
        f"Generated: {datetime.now(HKT).strftime('%Y-%m-%d %H:%M:%S')} HKT",
        "Clock starts at 09:30:00.000 or 17:00:00.000. Smaller queue-page delay is better.",
        "",
    ]
    if not groups:
        lines.append("No 9:30 or 5:00 events recorded yet.")
        return "\n".join(lines) + "\n"

    for slot in sorted(groups):
        rows = sorted(groups[slot], key=lambda item: int(item["at_ms"]))
        open_ms = int(slot.timestamp() * 1000)
        clicks = [row for row in rows if row.get("event") == "new-booking-click"]
        queues = [row for row in rows if row.get("event") == "queue-page"]
        first_click = int(clicks[0]["at_ms"]) if clicks else None
        first_queue = int(queues[0]["at_ms"]) if queues else None
        lines.append(f"Slot {slot.strftime('%Y-%m-%d %H:%M')} HKT")
        lines.append(f"  Open:           {slot.strftime('%H:%M:%S.000')}")
        lines.append(f"  Focus/reload:   {_fmt(next((int(r['at_ms']) for r in rows if r.get('event') == 'focus-reload'), None))}")
        lines.append(f"  First click:    {_fmt(first_click)}  ({_delta(open_ms, first_click)} after open)")
        lines.append(f"  Queue page:     {_fmt(first_queue)}  ({_delta(open_ms, first_queue)} after open)")
        if first_click is not None and first_queue is not None:
            lines.append(f"  Click → queue:  {_delta(first_click, first_queue)}")
        if first_queue is not None:
            lines.append(f"  Queue URL:      {queues[0].get('url', '—')}")
            lines.append("  Result:         reached the queuing page")
        elif first_click is not None:
            lines.append("  Result:         New Booking was clicked; queuing page was not seen")
        else:
            lines.append("  Result:         no New Booking click and no queuing page")
        lines.append("")
    return "\n".join(lines)


def append_event(event: dict) -> None:
    if "at_ms" not in event:
        event["at_ms"] = int(datetime.now(HKT).timestamp() * 1000)
    event["logged_hkt"] = datetime.now(HKT).isoformat(timespec="milliseconds")
    with LOG_PATH.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, ensure_ascii=False) + "\n")
    REPORT_PATH.write_text(render_report(), encoding="utf-8")


class Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/log":
            self.send_response(404)
            self.end_headers()
            return
        length = int(self.headers.get("Content-Length", "0") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            event = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self.send_response(400)
            self.end_headers()
            return
        if not isinstance(event, dict):
            self.send_response(400)
            self.end_headers()
            return
        append_event(event)
        self.send_response(204)
        self.end_headers()

    def log_message(self, fmt: str, *args) -> None:
        return


def serve() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 8765), Handler)
    print(f"Queue log on 127.0.0.1:8765 -> {LOG_PATH}", flush=True)
    server.serve_forever()


def main() -> None:
    if "--report" in sys.argv:
        print(render_report(), end="")
        return
    serve()


if __name__ == "__main__":
    main()

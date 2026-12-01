#!/usr/bin/env python3
"""Launch one Chrome window for KSC booking queue, rush pre-login, auto-login."""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time as dt_time, timedelta
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

BOOKING_URL = "https://booking.kscgolf.org.hk"
CHROME_BINARY = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
CHROME_LOCAL_STATE = Path.home() / "Library/Application Support/Google/Chrome/Local State"
DEFAULT_CHROME_PROFILE = "dennis.kschong"
ALLOWED_HOST = "booking.kscgolf.org.hk"
QUEUE_LABEL = "Number of user in queue ahead of you:"
QUEUE_RE = re.compile(
    r"Number of user in queue ahead of you:\s*(\d+)",
    re.IGNORECASE,
)

USERNAME_SELECTOR = "input#username"
PASSWORD_SELECTOR = "input#password"
SUBMIT_SELECTOR = 'button.login-btn[type="submit"]'

POLL_INTERVAL_SEC = 2.0
IDLE_POLL_INTERVAL_SEC = 15.0
HEARTBEAT_IDLE_SEC = 120.0
GRACE_AFTER_FIRST_QUEUE_SEC = 60.0
MAX_POLL_WITHOUT_QUEUE_SEC = 3 * 60 * 60
LOGIN_POLL_INTERVAL_SEC = 0.25
LAUNCH_STAGGER_SEC = 2.5
BOOKING_GOTO_TIMEOUT_MS = 60_000
BOOKING_ERROR_RETRY_SEC = 30.0
BOOKING_ERROR_MAX_RETRIES = 5
# One window only: KSC/NoQ typically allows one live session per account;
# extra logins with the same ID can kick earlier sessions and hurt queue position.
WINDOW_COUNT = 1

HKT = ZoneInfo("Asia/Hong_Kong")
# KSC releases tee times at these times (Hong Kong). NoQ is common right here.
BOOKING_OPENS_HKT = (dt_time(9, 30), dt_time(17, 0))
RUSH_LEAD_MINUTES = 5
RUSH_TAIL_MINUTES = 45

MENU_BAR_INSET = 25
DOCK_INSET = 80

REPO_ROOT = Path(__file__).resolve().parent
PROFILES_PARENT = REPO_ROOT / "ksc-profiles"
SUMMARY_JSON = REPO_ROOT / "ksc-run-summary.json"
SUMMARY_TXT = REPO_ROOT / "ksc-run-summary.txt"


@dataclass
class RunSummary:
    run_started_hkt: str = ""
    chrome_opened_hkt: str | None = None
    first_queue_hkt: str | None = None
    first_queue_by_window: dict = field(default_factory=dict)
    all_positions_at_win: list = field(default_factory=list)
    winner_decided_hkt: str | None = None
    winner_window: int | None = None
    winner_queue: int | None = None
    no_queue_fallback: bool = False
    login_submitted_hkt: str | None = None
    booking_ready_hkt: str | None = None
    booking_url: str | None = None


def hkt_iso(now: datetime | None = None) -> str:
    return (now or now_hkt()).isoformat()


def _parse_hkt_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _delta_sec(start: str | None, end: str | None) -> float | None:
    a, b = _parse_hkt_iso(start), _parse_hkt_iso(end)
    if not a or not b:
        return None
    return max(0.0, (b - a).total_seconds())


def persist_summary(summary: RunSummary) -> None:
    data = asdict(summary)
    data["sec_chrome_to_first_queue"] = _delta_sec(
        summary.chrome_opened_hkt, summary.first_queue_hkt
    )
    data["sec_first_queue_to_winner"] = _delta_sec(
        summary.first_queue_hkt, summary.winner_decided_hkt
    )
    data["sec_winner_to_login"] = _delta_sec(
        summary.winner_decided_hkt, summary.login_submitted_hkt
    )
    data["sec_chrome_to_booking"] = _delta_sec(
        summary.chrome_opened_hkt, summary.booking_ready_hkt
    )
    try:
        SUMMARY_JSON.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except OSError:
        pass

    lines = [
        "KSC run summary (auto-updated)",
        f"Run started:        {summary.run_started_hkt}",
        f"Chrome opened:      {summary.chrome_opened_hkt or '—'}",
        f"First queue times:  {summary.first_queue_by_window or '—'}",
        f"First any queue:    {summary.first_queue_hkt or '—'}",
        (
            f"Winner:             W{summary.winner_window} queue {summary.winner_queue}"
            if summary.winner_window
            else "Winner:             —"
        ),
        f"All at decision:    {summary.all_positions_at_win or '—'}",
        f"NoQ fallback:       {summary.no_queue_fallback}",
        f"Login submitted:    {summary.login_submitted_hkt or '—'}",
        f"Booking ready:      {summary.booking_ready_hkt or '—'}",
        f"URL:                {summary.booking_url or '—'}",
        "",
        "Seconds:",
        f"  Chrome → first queue:  {data.get('sec_chrome_to_first_queue')}",
        f"  First queue → winner:  {data.get('sec_first_queue_to_winner')}",
        f"  Winner → login:        {data.get('sec_winner_to_login')}",
        f"  Chrome → booking:      {data.get('sec_chrome_to_booking')}",
        "",
        "Analyze: python ksc_analyze_run.py",
    ]
    try:
        SUMMARY_TXT.write_text("\n".join(lines), encoding="utf-8")
    except OSError:
        pass

# Strip Playwright/Patchright defaults that trigger Chrome warning bars and automation tells.
PATCHRIGHT_IGNORE_DEFAULT_ARGS = [
    "--no-sandbox",
    "--enable-automation",
    "--disable-blink-features=AutomationControlled",
]


def normalize_hostname(hostname: str | None) -> str:
    return str(hostname or "").strip().lower().rstrip(".")


def is_blocked_host(hostname: str | None) -> bool:
    host = normalize_hostname(hostname)
    return (
        host == "noq.hk"
        or host.endswith(".noq.hk")
        or host == "noq.com.hk"
        or host.endswith(".noq.com.hk")
    )


def is_allowed_host(hostname: str | None) -> bool:
    return normalize_hostname(hostname) == ALLOWED_HOST


def is_login_route(pathname: str | None) -> bool:
    path = str(pathname or "/").rstrip("/") or "/"
    return bool(re.search(r"/login$", path))


def is_cloudflare_origin_error(text: str | None) -> bool:
    if not text:
        return False
    lower = text.lower()
    return "error 522" in lower or (
        "cloudflare" in lower and "connection timed out" in lower
    )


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


def direct_login_ready(
    *,
    in_rush: bool,
    on_noq: bool,
    on_login: bool,
    have_queue_number: bool,
) -> bool:
    """Outside 9:30 and 5:00 PM, a visible login form is the job. Do not wait for the rush."""
    return (not in_rush) and (not on_noq) and on_login and (not have_queue_number)


def seconds_since_booking_open(now: datetime | None = None) -> float | None:
    """Seconds after today's 9:30 or 17:00 HKT open, if we are in the rush tail window."""
    now = now or now_hkt()
    for open_time in BOOKING_OPENS_HKT:
        open_dt = datetime.combine(now.date(), open_time, tzinfo=HKT)
        end = open_dt + timedelta(minutes=RUSH_TAIL_MINUTES)
        if open_dt <= now <= end:
            return (now - open_dt).total_seconds()
    return None


def slot_on_login_page(page) -> bool:
    host = hostname_from_page(page)
    if not is_allowed_host(host) or is_blocked_host(host):
        return False
    try:
        return is_login_route(urlparse(page.url).path)
    except Exception:
        return False


def wait_until_rush_start() -> None:
    """Sleep until a few minutes before the next 9:30 / 17:00 HKT open (no Chrome yet)."""
    announced = False
    while True:
        now = now_hkt()
        if in_booking_rush_window(now):
            print(
                f"Rush window active ({now.strftime('%H:%M')} HKT). Launching browsers now.",
                flush=True,
            )
            return
        nxt = next_booking_open(now)
        start = rush_start_before(nxt)
        if now >= start:
            print(
                f"Launching browsers for {nxt.strftime('%H:%M')} HKT booking open.",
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


def use_fast_queue_poll(
    on_noq: bool,
    grace_started: bool,
    any_position: bool,
    in_rush_window: bool,
) -> bool:
    """Fast 2s polling during rush / NoQ; slow standby off-peak (direct login is normal)."""
    return on_noq or grace_started or any_position or in_rush_window


def slot_status_label(
    page,
    queue_pos: int | None,
    window_index: int,
    *,
    host: str | None = None,
    text: str | None = None,
) -> str:
    label = f"W{window_index + 1}"
    if queue_pos is not None:
        return f"{label}={queue_pos}"
    if host is None:
        host = hostname_from_page(page)
    if text is None:
        text = read_body_text_safe(page)
    if is_blocked_host(host):
        if queue_pos is None and text and QUEUE_RE.search(text):
            return f"{label}=wait"
        return f"{label}=noq"
    if is_cloudflare_origin_error(text):
        return f"{label}=522"
    try:
        parsed = urlparse(page.url)
        if is_allowed_host(host) and is_login_route(parsed.path):
            return f"{label}=login"
    except Exception:
        pass
    return f"{label}=…"


def parse_queue_position(text: str | None) -> int | None:
    if not text:
        return None
    match = QUEUE_RE.search(text)
    if match:
        return int(match.group(1))
    return None


def choose_winner_index(positions: list[int | None]) -> int | None:
    """Lower queue number wins; ties favor the leftmost (smallest index)."""
    best_idx: int | None = None
    best_val: int | None = None
    for i, pos in enumerate(positions):
        if pos is None:
            continue
        if best_val is None or pos < best_val:
            best_val = pos
            best_idx = i
    return best_idx


def queue_decision_ready(
    positions: list[int | None],
    grace_started_at: float | None,
    now: float,
) -> bool:
    """All numeric, or grace elapsed after the first numeric position."""
    if not positions:
        return False
    numeric = [p for p in positions if p is not None]
    if len(numeric) == len(positions) and len(positions) > 0:
        return True
    if grace_started_at is not None and numeric:
        if now - grace_started_at >= GRACE_AFTER_FIRST_QUEUE_SEC:
            return True
    return False


def get_desktop_bounds() -> tuple[int, int, int, int]:
    """Return (x, y, width, height) for usable screen area."""
    script = """
    tell application "Finder"
        set b to bounds of window of desktop
        return (item 1 of b) & "," & (item 2 of b) & "," & (item 3 of b) & "," & (item 4 of b)
    end tell
    """
    try:
        out = subprocess.check_output(
            ["osascript", "-e", script],
            text=True,
            timeout=10,
        ).strip()
        parts = [int(p.strip()) for p in out.split(",")]
        if len(parts) == 4:
            x1, y1, x2, y2 = parts
            w = max(x2 - x1, 800)
            h = max(y2 - y1, 600)
            return x1, y1 + MENU_BAR_INSET, w, h - MENU_BAR_INSET - DOCK_INSET
    except (subprocess.SubprocessError, ValueError, OSError):
        pass
    return 0, MENU_BAR_INSET, 1920, 1000


def window_layout(count: int = WINDOW_COUNT) -> list[tuple[int, int, int, int]]:
    """List of (x, y, width, height) for each window."""
    x0, y0, total_w, total_h = get_desktop_bounds()
    col_w = max(total_w // count, 400)
    return [(x0 + i * col_w, y0, col_w, total_h) for i in range(count)]


def load_credentials() -> tuple[str, str]:
    from dotenv import load_dotenv

    load_dotenv(REPO_ROOT / ".env")
    username = os.environ.get("KSC_USERNAME", "").strip()
    password = os.environ.get("KSC_PASSWORD", "")
    if not username or not password:
        print(
            "Missing KSC_USERNAME or KSC_PASSWORD in .env",
            file=sys.stderr,
        )
        print(f"Copy {REPO_ROOT / '.env.example'} to .env and fill in credentials.", file=sys.stderr)
        sys.exit(1)
    return username, password


def remove_profile_dir(path: Path) -> None:
    if not path.exists():
        return
    for attempt in range(5):
        try:
            shutil.rmtree(path)
            return
        except OSError:
            time.sleep(0.5 * (attempt + 1))


@dataclass
class Slot:
    index: int
    profile_dir: Path
    context: object
    page: object
    booking_retries: int = 0
    last_booking_retry_at: float = 0.0
    empty_body_polls: int = 0
    rush_login_done: bool = False
    rush_login_attempts: int = 0


RUSH_PRELOGIN_MAX_ATTEMPTS = 5


def ensure_single_page(context) -> object:
    if context.pages:
        page = context.pages[0]
        for extra in context.pages[1:]:
            try:
                extra.close()
            except Exception:
                pass
        return page
    return context.new_page()


def read_body_text_safe(page) -> str | None:
    try:
        return page.locator("body").inner_text(timeout=3000)
    except Exception:
        return None


def hostname_from_page(page) -> str:
    try:
        host = urlparse(page.url).hostname
        return normalize_hostname(host)
    except Exception:
        return ""


def login_evaluate_js(username: str, password: str) -> str:
    """Build page.evaluate body; mirrors content.js React native value setter."""
    u = username.replace("\\", "\\\\").replace("'", "\\'")
    p = password.replace("\\", "\\\\").replace("'", "\\'")
    return f"""
    () => {{
      const username = '{u}';
      const password = '{p}';
      const userEl = document.querySelector({USERNAME_SELECTOR!r});
      const passEl = document.querySelector({PASSWORD_SELECTOR!r});
      const btn = document.querySelector({SUBMIT_SELECTOR!r});
      if (!userEl || !passEl || !btn) return false;
      const setter = Object.getOwnPropertyDescriptor(
        HTMLInputElement.prototype,
        'value'
      )?.set;
      function setNativeValue(input, value) {{
        if (typeof setter === 'function') {{
          setter.call(input, value);
        }} else {{
          input.value = value;
        }}
        input.dispatchEvent(new Event('input', {{ bubbles: true }}));
        input.dispatchEvent(new Event('change', {{ bubbles: true }}));
      }}
      setNativeValue(userEl, username);
      setNativeValue(passEl, password);
      btn.click();
      return true;
    }}
    """


def try_submit_login(page, username: str, password: str) -> bool:
    host = hostname_from_page(page)
    if is_blocked_host(host) or not is_allowed_host(host):
        return False
    parsed = urlparse(page.url)
    if not is_login_route(parsed.path):
        return False
    try:
        page.wait_for_selector(USERNAME_SELECTOR, timeout=5000)
        page.wait_for_selector(PASSWORD_SELECTOR, timeout=5000)
        page.wait_for_selector(SUBMIT_SELECTOR, timeout=5000)
    except Exception:
        return False
    js = login_evaluate_js(username, password)
    try:
        return bool(page.evaluate(js))
    except Exception:
        return False


def close_slot(slot: Slot, profile_dirs: list[Path]) -> None:
    try:
        slot.context.close()
    except Exception:
        pass
    remove_profile_dir(slot.profile_dir)
    if slot.profile_dir in profile_dirs:
        profile_dirs.remove(slot.profile_dir)


def format_status_line(slots: list[Slot], positions: list[int | None], bodies: list[str | None]) -> str:
    parts = [
        slot_status_label(
            slot.page,
            pos,
            slot.index,
            host=hostname_from_page(slot.page),
            text=bodies[i],
        )
        for i, (slot, pos) in enumerate(zip(slots, positions))
    ]
    return " | ".join(parts)


def print_status(
    slots: list[Slot],
    positions: list[int | None],
    bodies: list[str | None],
    *,
    last_line: str | None,
    force: bool = False,
) -> str:
    line = format_status_line(slots, positions, bodies)
    if force or line != last_line:
        ts = time.strftime("%H:%M:%S")
        print(f"[{ts}] Queue: {line}", flush=True)
        return line
    return last_line or line


def open_booking_url(page, label: str) -> None:
    try:
        page.goto(
            BOOKING_URL,
            wait_until="domcontentloaded",
            timeout=BOOKING_GOTO_TIMEOUT_MS,
        )
    except Exception as exc:
        print(f"{label}: initial load slow or failed ({exc!s}); continuing", flush=True)
    try:
        page.wait_for_load_state("domcontentloaded", timeout=15_000)
    except Exception:
        pass


def maybe_retry_booking_origin(slot: Slot, now: float) -> None:
    """Retry booking URL only on the origin host (never on NoQ)."""
    host = hostname_from_page(slot.page)
    if not is_allowed_host(host) or is_blocked_host(host):
        return
    text = read_body_text_safe(slot.page)
    if not is_cloudflare_origin_error(text):
        return
    if slot.booking_retries >= BOOKING_ERROR_MAX_RETRIES:
        return
    if now - slot.last_booking_retry_at < BOOKING_ERROR_RETRY_SEC:
        return
    slot.booking_retries += 1
    slot.last_booking_retry_at = now
    print(
        f"Window {slot.index + 1}: Cloudflare 522 — retry "
        f"{slot.booking_retries}/{BOOKING_ERROR_MAX_RETRIES} (not on NoQ)",
        flush=True,
    )
    open_booking_url(slot.page, f"Window {slot.index + 1}")


def maybe_rush_pre_login(
    slot: Slot,
    username: str,
    password: str,
    in_rush: bool,
) -> None:
    """During rush, log each window in once on booking /login (never on NoQ)."""
    if not in_rush or slot.rush_login_done:
        return
    if slot.rush_login_attempts >= RUSH_PRELOGIN_MAX_ATTEMPTS:
        return
    if not slot_on_login_page(slot.page):
        return
    if try_submit_login(slot.page, username, password):
        slot.rush_login_done = True
        print(
            f"Window {slot.index + 1}: login submitted before queue (rush pre-login).",
            flush=True,
        )
    else:
        slot.rush_login_attempts += 1


def maybe_recover_stalled_slot(
    slot: Slot,
    now: float,
    host: str,
    text: str | None,
) -> None:
    """Reload booking URL when a window stays blank (never on NoQ)."""
    if is_blocked_host(host):
        slot.empty_body_polls = 0
        return
    if text and len(text.strip()) >= 40:
        slot.empty_body_polls = 0
        return
    if text and is_cloudflare_origin_error(text):
        return
    slot.empty_body_polls += 1
    if slot.empty_body_polls < 3:
        return
    if slot.booking_retries >= BOOKING_ERROR_MAX_RETRIES:
        return
    if now - slot.last_booking_retry_at < BOOKING_ERROR_RETRY_SEC:
        return
    slot.booking_retries += 1
    slot.last_booking_retry_at = now
    slot.empty_body_polls = 0
    print(
        f"Window {slot.index + 1}: still loading — retry "
        f"{slot.booking_retries}/{BOOKING_ERROR_MAX_RETRIES} (not on NoQ)",
        flush=True,
    )
    open_booking_url(slot.page, f"Window {slot.index + 1}")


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


def run_native_chrome(wait_first: bool) -> None:
    """Open booking in the user's Chrome; the extension logs in on /login."""
    if wait_first:
        wait_until_rush_start()
    summary = RunSummary(run_started_hkt=hkt_iso())
    persist_summary(summary)
    target = open_extension_chrome(BOOKING_URL)
    print(f"Opening {BOOKING_URL} in {target} …", flush=True)
    print(
        "This uses your normal Chrome, where the KSC Auto Login extension is installed. "
        "It fills /login. A separate automated window does not have that extension.",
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


def run_launcher() -> None:
    from patchright.sync_api import sync_playwright

    username, password = load_credentials()
    summary = RunSummary(run_started_hkt=hkt_iso())
    persist_summary(summary)
    PROFILES_PARENT.mkdir(parents=True, exist_ok=True)

    profile_dirs: list[Path] = []
    slots: list[Slot] = []
    contexts_to_close: list = []

    layouts = window_layout(WINDOW_COUNT)
    poll_start = time.monotonic()
    grace_started_at: float | None = None

    def cleanup(*_args) -> None:
        for ctx in contexts_to_close:
            try:
                ctx.close()
            except Exception:
                pass
        for d in list(profile_dirs):
            remove_profile_dir(d)

    signal.signal(signal.SIGINT, lambda s, f: (cleanup(), sys.exit(130)))
    signal.signal(signal.SIGTERM, lambda s, f: (cleanup(), sys.exit(143)))

    try:
        with sync_playwright() as p:
            for i, (wx, wy, ww, wh) in enumerate(layouts):
                profile = Path(tempfile.mkdtemp(prefix=f"ksc-win{i + 1}-", dir=PROFILES_PARENT))
                profile_dirs.append(profile)
                if i > 0:
                    time.sleep(LAUNCH_STAGGER_SEC)
                context = p.chromium.launch_persistent_context(
                    user_data_dir=str(profile),
                    channel="chrome",
                    headless=False,
                    no_viewport=True,
                    chromium_sandbox=True,
                    ignore_default_args=PATCHRIGHT_IGNORE_DEFAULT_ARGS,
                    args=[
                        f"--window-position={wx},{wy}",
                        f"--window-size={ww},{wh}",
                        "--no-first-run",
                        "--no-default-browser-check",
                    ],
                )
                contexts_to_close.append(context)
                page = ensure_single_page(context)
                print(f"Window {i + 1}: opening {BOOKING_URL} …", flush=True)
                open_booking_url(page, f"Window {i + 1}")
                slots.append(Slot(index=i, profile_dir=profile, context=context, page=page))

            summary.chrome_opened_hkt = hkt_iso()
            persist_summary(summary)

            hkt_now = now_hkt()
            if in_booking_rush_window(hkt_now):
                print(
                    "Booking rush window (9:30 or 17:00 HKT): fast polling for NoQ queue numbers.",
                    flush=True,
                )
            else:
                nxt = next_booking_open(hkt_now)
                print(
                    f"Off rush hours — direct login is normal until then. "
                    f"Next open: {nxt.strftime('%a %H:%M')} HKT "
                    f"(~{minutes_until(nxt, hkt_now):.0f} min).",
                    flush=True,
                )
            print("Polling queue positions (no reload on NoQ) …", flush=True)
            print(
                "On /login, submit once from .env. Outside 9:30 and 5:00 PM that happens immediately.",
                flush=True,
            )
            winner: Slot | None = None
            last_status_line: str | None = None
            last_status_print_at = time.monotonic()
            standby_announced = False

            while winner is None:
                now = time.monotonic()
                if now - poll_start > MAX_POLL_WITHOUT_QUEUE_SEC:
                    print("No decision within 3 hours; leaving all windows open.", flush=True)
                    break

                in_rush = in_booking_rush_window()
                bodies: list[str | None] = []
                positions: list[int | None] = []
                on_noq = False
                for slot in slots:
                    host = hostname_from_page(slot.page)
                    text = read_body_text_safe(slot.page)
                    bodies.append(text)
                    if is_blocked_host(host):
                        on_noq = True
                    maybe_rush_pre_login(slot, username, password, in_rush)
                    maybe_retry_booking_origin(slot, now)
                    maybe_recover_stalled_slot(slot, now, host, text)
                    if is_blocked_host(host):
                        positions.append(parse_queue_position(text))
                    else:
                        positions.append(parse_queue_position(text))

                if any(p is not None for p in positions) and grace_started_at is None:
                    grace_started_at = now

                for idx, pos in enumerate(positions):
                    if pos is None:
                        continue
                    key = f"W{idx + 1}"
                    if key not in summary.first_queue_by_window:
                        summary.first_queue_by_window[key] = {
                            "position": pos,
                            "at_hkt": hkt_iso(),
                        }
                        if summary.first_queue_hkt is None:
                            summary.first_queue_hkt = hkt_iso()
                        persist_summary(summary)

                login_slots = [s for s in slots if slot_on_login_page(s.page)]
                if winner is None and direct_login_ready(
                    in_rush=in_rush,
                    on_noq=on_noq,
                    on_login=bool(login_slots),
                    have_queue_number=any(p is not None for p in positions),
                ):
                    winner = login_slots[0]
                    summary.no_queue_fallback = True
                    summary.winner_decided_hkt = hkt_iso()
                    summary.winner_window = winner.index + 1
                    summary.winner_queue = None
                    persist_summary(summary)
                    print(
                        "Off rush hours — login form is up. Submitting once.",
                        flush=True,
                    )
                    for slot in slots:
                        if slot is not winner:
                            close_slot(slot, profile_dirs)
                    slots = [winner]
                    contexts_to_close = [winner.context]
                    try:
                        winner.page.bring_to_front()
                    except Exception:
                        pass
                    break

                fast_poll = use_fast_queue_poll(
                    on_noq,
                    grace_started_at is not None,
                    any(p is not None for p in positions),
                    in_rush,
                )
                if not fast_poll and not standby_announced:
                    nxt = next_booking_open()
                    print(
                        "Standby: NoQ usually appears at 9:30 AM and 5:00 PM HKT when booking opens. "
                        "Seeing login now is normal outside those times. "
                        f"Next open {nxt.strftime('%a %H:%M')} HKT. "
                        f"Status only when it changes; heartbeat every {int(HEARTBEAT_IDLE_SEC)}s.",
                        flush=True,
                    )
                    standby_announced = True

                line = format_status_line(slots, positions, bodies)
                force_print = (
                    not fast_poll and now - last_status_print_at >= HEARTBEAT_IDLE_SEC
                )
                if force_print or line != last_status_line:
                    last_status_line = print_status(
                        slots,
                        positions,
                        bodies,
                        last_line=last_status_line,
                        force=force_print,
                    )
                    last_status_print_at = now

                if queue_decision_ready(positions, grace_started_at, now):
                    win_idx = choose_winner_index(positions)
                    if win_idx is None:
                        break
                    winner = slots[win_idx]
                    summary.winner_decided_hkt = hkt_iso()
                    summary.winner_window = winner.index + 1
                    summary.winner_queue = positions[win_idx]
                    summary.all_positions_at_win = positions
                    persist_summary(summary)
                    print(
                        f"Winner: Window {winner.index + 1} "
                        f"(queue {positions[win_idx]}). Closing others.",
                        flush=True,
                    )
                    for slot in slots:
                        if slot is not winner:
                            close_slot(slot, profile_dirs)
                    slots = [winner]
                    contexts_to_close = [winner.context]
                    try:
                        winner.page.bring_to_front()
                    except Exception:
                        pass
                    break

                if winner is None:
                    since_open = seconds_since_booking_open()
                    if (
                        since_open is not None
                        and since_open >= 90
                        and not on_noq
                        and not any(p is not None for p in positions)
                    ):
                        login_slots = [s for s in slots if slot_on_login_page(s.page)]
                        if login_slots:
                            winner = login_slots[0]
                            summary.no_queue_fallback = True
                            summary.winner_decided_hkt = hkt_iso()
                            summary.winner_window = winner.index + 1
                            summary.winner_queue = None
                            persist_summary(summary)
                            print(
                                "NoQ queue numbers not seen — site went straight to login. "
                                f"Keeping window {winner.index + 1}, closing others.",
                                flush=True,
                            )
                            for slot in slots:
                                if slot is not winner:
                                    close_slot(slot, profile_dirs)
                            slots = [winner]
                            contexts_to_close = [winner.context]
                            try:
                                winner.page.bring_to_front()
                            except Exception:
                                pass
                            break

                interval = POLL_INTERVAL_SEC if fast_poll else IDLE_POLL_INTERVAL_SEC
                time.sleep(interval)

            if winner:
                print("Waiting for redirect to login …", flush=True)
                logged_in = winner.rush_login_done and not slot_on_login_page(
                    winner.page
                )
                booking_ready = False
                while True:
                    try:
                        if winner.page.is_closed():
                            print("Winner window closed.", flush=True)
                            break
                    except Exception:
                        break

                    host = hostname_from_page(winner.page)
                    parsed = urlparse(winner.page.url)
                    path = parsed.path or "/"
                    if (
                        is_allowed_host(host)
                        and not is_blocked_host(host)
                        and not is_login_route(path)
                        and path.rstrip("/") != ""
                    ):
                        if not booking_ready:
                            summary.booking_ready_hkt = hkt_iso()
                            summary.booking_url = winner.page.url
                            persist_summary(summary)
                            print(
                                f"Booking ready at {winner.page.url} — pick your tee time in Chrome.",
                                flush=True,
                            )
                            booking_ready = True
                    if (
                        not logged_in
                        and is_allowed_host(host)
                        and not is_blocked_host(host)
                        and is_login_route(path)
                    ):
                        if try_submit_login(winner.page, username, password):
                            summary.login_submitted_hkt = hkt_iso()
                            persist_summary(summary)
                            print("Login submitted; waiting for booking page …", flush=True)
                            logged_in = True

                    time.sleep(LOGIN_POLL_INTERVAL_SEC)

                print("Press Ctrl+C to exit and clean up profiles, or close Chrome.", flush=True)
                while True:
                    try:
                        if winner.page.is_closed():
                            break
                    except Exception:
                        break
                    time.sleep(1)
            else:
                print("Press Ctrl+C to exit and clean up profiles.", flush=True)
                while True:
                    try:
                        if all(s.page.is_closed() for s in slots):
                            break
                    except Exception:
                        break
                    time.sleep(1)

    finally:
        cleanup()


def resolve_run_mode(*, native: bool, patchright: bool) -> str:
    """Default opens the dennis.kschong Chrome profile so the extension can log in.

    --patchright starts a separate empty Chrome and types the password from .env.
    That window does not have the extension.
    """
    if native and patchright:
        raise ValueError("Pass only one of --native or --patchright.")
    if patchright:
        return "launcher"
    return "native"


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(
        description="KSC pre-queue launcher (one Chrome window, Hong Kong booking times).",
    )
    parser.add_argument(
        "--wait-for-open",
        action="store_true",
        help="Sleep until 5 minutes before the next 9:30 or 17:00 HKT open, then open Chrome.",
    )
    parser.add_argument(
        "--patchright",
        action="store_true",
        help="Submit /login from .env in one controlled Chrome window. This is the default.",
    )
    parser.add_argument(
        "--native",
        action="store_true",
        help="Open the booking site in your normal Chrome and do not submit login.",
    )
    args = parser.parse_args()
    wait = args.wait_for_open or os.environ.get("KSC_WAIT_FOR_OPEN", "").strip() in (
        "1",
        "true",
        "yes",
    )
    try:
        mode = resolve_run_mode(native=args.native, patchright=args.patchright)
    except ValueError as exc:
        parser.error(str(exc))
    if mode == "native":
        run_native_chrome(wait)
    else:
        if wait:
            wait_until_rush_start()
        run_launcher()


if __name__ == "__main__":
    main()
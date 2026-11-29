#!/bin/bash
# Install a one-time launchd job: runs Start_KSC_Queue_At_930am.command tomorrow ~09:20 HKT.
set -euo pipefail
REPO="$(cd "$(dirname "$0")" && pwd)"
LABEL="com.ksc.auto.queue-930-once"
PLIST="$HOME/Library/LaunchAgents/${LABEL}.plist"
WRAPPER="$REPO/.launchd/run_930am_once.sh"
LOG="$REPO/ksc-launchd.log"

mkdir -p "$REPO/.launchd"

read -r MONTH DAY HOUR MINUTE <<<"$(
  python3 <<'PY'
from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo
hkt = ZoneInfo("Asia/Hong_Kong")
tomorrow = (datetime.now(hkt) + timedelta(days=1)).date()
t = time(9, 20)
run = datetime.combine(tomorrow, t, tzinfo=hkt)
print(run.month, run.day, run.hour, run.minute)
PY
)"

cat >"$WRAPPER" <<WRAP
#!/bin/bash
set -euo pipefail
echo "===== launchd $(date) =====" >> "$LOG"
exec /bin/bash "$REPO/Start_KSC_Queue_At_930am.command"
WRAP
chmod +x "$WRAPPER"

cat >"$PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>${LABEL}</string>
  <key>ProgramArguments</key>
  <array>
    <string>${WRAPPER}</string>
  </array>
  <key>StartCalendarInterval</key>
  <dict>
    <key>Month</key><integer>${MONTH}</integer>
    <key>Day</key><integer>${DAY}</integer>
    <key>Hour</key><integer>${HOUR}</integer>
    <key>Minute</key><integer>${MINUTE}</integer>
  </dict>
  <key>StandardOutPath</key>
  <string>${LOG}</string>
  <key>StandardErrorPath</key>
  <string>${LOG}</string>
  <key>RunAtLoad</key>
  <false/>
</dict>
</plist>
PLIST

# Replace any previous one-shot job
launchctl bootout "gui/$(id -u)" "$PLIST" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"

echo "Scheduled KSC 9:30 AM queue for tomorrow: ${MONTH}/${DAY} at ${HOUR}:$(printf '%02d' "${MINUTE}") (Mac local calendar; set system timezone to Hong Kong)."
echo "Plist: $PLIST"
echo ""
echo "Requirements: Mac awake and on power at that time (launchd does not wake a sleeping Mac)."
echo "Cancel: launchctl bootout gui/\$(id -u) \"$PLIST\""
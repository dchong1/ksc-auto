#!/bin/bash
# Run from Finder (double-click) or Terminal: open ~/ksc-auto/Start_KSC_Queue_At_5pm.command
# Double-click in Cursor only opens this file — it does not execute.
set -euo pipefail
REPO="$(cd "$(dirname "$0")" && pwd)"
cd "$REPO"
LOG="$REPO/ksc-launcher.log"

exec > >(tee -a "$LOG") 2>&1

osascript -e 'tell application "Terminal" to activate' 2>/dev/null || true

on_fail() {
  local code=$?
  if [[ $code -ne 0 ]]; then
    echo ""
    echo "Stopped with error (exit $code). Log: $LOG"
    read -r -p "Press Return to close…"
  fi
}
trap on_fail EXIT

echo "===== $(date) Start_KSC_Queue_At_5pm ====="

if [[ ! -d .venv ]]; then
  echo "Missing .venv — run setup from README first."
  exit 1
fi

# shellcheck source=/dev/null
source .venv/bin/activate

export KSC_UNATTENDED=1
export KSC_WAIT_FOR_OPEN=1

echo "KSC — wait until ~16:55 HKT, then open the dennis.kschong Chrome profile."
echo "The dennis.kschong extension logs in if needed, then clicks New Booking at 17:00 to enter NoQ. Repo: $REPO"
echo ""

# Ctrl+C / success: disable trap so we do not prompt "Press Return"
trap - EXIT
exec caffeinate -dims python ksc_launcher.py --wait-for-open --native
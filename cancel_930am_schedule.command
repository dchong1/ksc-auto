#!/bin/bash
set -euo pipefail
PLIST="$HOME/Library/LaunchAgents/com.ksc.auto.queue-930-once.plist"
if [[ -f "$PLIST" ]]; then
  launchctl bootout "gui/$(id -u)" "$PLIST" 2>/dev/null || true
  rm -f "$PLIST"
  echo "Canceled tomorrow's 9:30 AM KSC launchd schedule."
else
  echo "No schedule found."
fi
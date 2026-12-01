#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"

if [[ -n "${KSC_UNATTENDED:-}" ]]; then
  caffeinate -dims python3 ksc_launcher.py "$@"
else
  python3 ksc_launcher.py "$@"
  echo ""
  read -r -p "Press Return to close…"
fi

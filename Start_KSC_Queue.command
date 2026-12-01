#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"

if [[ ! -d .venv ]]; then
  echo "Python virtual environment not found."
  echo ""
  echo "Run these commands once:"
  echo "  python3 -m venv .venv"
  echo "  source .venv/bin/activate"
  echo "  pip install -r requirements.txt"
  echo "  cp .env.example .env"
  echo "  # edit .env with your KSC credentials"
  echo ""
  read -r -p "Press Return to close…"
  exit 1
fi

# shellcheck source=/dev/null
source .venv/bin/activate

if [[ "${1:-}" == "--patchright" && ! -f .env ]]; then
  echo ".env required for the separate automated Chrome."
  echo "Double-click with no arguments to use the dennis.kschong profile and the extension."
  read -r -p "Press Return to close…"
  exit 1
fi

if [[ $# -eq 0 ]]; then
  set -- --native
fi

if [[ "${1:-}" == "--wait" ]]; then
  export KSC_WAIT_FOR_OPEN=1
fi

if [[ -n "${KSC_UNATTENDED:-}" ]]; then
  caffeinate -dims python ksc_launcher.py "$@"
else
  python ksc_launcher.py "$@"
  echo ""
  read -r -p "Press Return to close…"
fi
#!/usr/bin/env bash
# Removes what install.sh installed.
set -euo pipefail
cd "$(dirname "$0")"
sudo systemctl disable --now flux-pro-display.service 2>/dev/null || true
sudo make uninstall
sudo rm -f /usr/local/bin/flux_display.py
sudo systemctl daemon-reload
sudo udevadm control --reload-rules

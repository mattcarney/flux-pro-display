#!/usr/bin/env bash
# One-step install for people who don't use a distro package.
# Installs to /usr/local and enables the systemd service.
set -euo pipefail
cd "$(dirname "$0")"

# Same lookup the daemon uses (no pipe: grep -q + pipefail gives false failures)
if ! python3 -c 'import ctypes, ctypes.util, sys; ctypes.CDLL(ctypes.util.find_library("usb-1.0") or "libusb-1.0.so.0")' 2>/dev/null; then
    echo "libusb-1.0 is required. Install it first, e.g.:" >&2
    echo "  Arch/CachyOS: sudo pacman -S libusb    Debian/Ubuntu: sudo apt install libusb-1.0-0" >&2
    echo "  Fedora:       sudo dnf install libusb1" >&2
    exit 1
fi

# Clean up files from the early single-file version, if present
sudo rm -f /usr/local/bin/flux_display.py

make
sudo make install
# Create the unprivileged service user before udev hands it the device
sudo systemd-sysusers /etc/sysusers.d/flux-pro-display.conf
sudo udevadm control --reload-rules
sudo udevadm trigger --attr-match=idVendor=2022 --attr-match=idProduct=0522 || true
sudo systemctl daemon-reload
sudo systemctl enable flux-pro-display.service
sudo systemctl restart flux-pro-display.service
systemctl --no-pager status flux-pro-display.service

#!/bin/bash
# Install the Flow TV player on a Raspberry Pi Zero that already shows a
# 480x320 framebuffer. Run it on the Pi as the user who should own playback:
#
#   bash scripts/install_player.sh
#
# The script uses sudo for packages, boot files, and systemd.
set -euo pipefail

if [[ "$(id -u)" -eq 0 && -z "${SUDO_USER:-}" ]]; then
  echo "Run this as the playback user, not as a root shell." >&2
  exit 1
fi

PLAYER_USER="${SUDO_USER:-$USER}"
PLAYER_HOME="$(getent passwd "$PLAYER_USER" | cut -d: -f6)"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

if [[ -z "$PLAYER_HOME" || ! -d "$PLAYER_HOME" ]]; then
  echo "Could not find a home directory for $PLAYER_USER" >&2
  exit 1
fi

echo "Installing Flow TV player for $PLAYER_USER ($PLAYER_HOME)"

sudo apt-get update
sudo apt-get install -y ffmpeg python3-requests
sudo usermod -aG video,render "$PLAYER_USER"

if [[ -f /boot/firmware/config.txt ]]; then
  BOOT=/boot/firmware
else
  BOOT=/boot
fi

if grep -q '^gpu_mem=' "$BOOT/config.txt"; then
  sudo sed -i 's/^gpu_mem=.*/gpu_mem=128/' "$BOOT/config.txt"
else
  echo "gpu_mem=128" | sudo tee -a "$BOOT/config.txt" >/dev/null
fi

if ! grep -q 'consoleblank=0' "$BOOT/cmdline.txt"; then
  sudo sed -i 's/[[:space:]]*$/ consoleblank=0/' "$BOOT/cmdline.txt"
fi

if systemctl list-unit-files --no-legend | awk '{print $1}' | grep -qx 'lightdm.service'; then
  sudo systemctl disable --now lightdm.service || true
fi
sudo systemctl set-default multi-user.target

mkdir -p "$PLAYER_HOME/flow_clips"
install -m 644 "$ROOT/flow_tv.py" "$PLAYER_HOME/flow_tv.py"

sed \
  -e "s/^User=.*/User=$PLAYER_USER/" \
  -e "s|^WorkingDirectory=.*|WorkingDirectory=$PLAYER_HOME|" \
  -e "s|^ExecStart=.*|ExecStart=/usr/bin/python3 $PLAYER_HOME/flow_tv.py|" \
  "$ROOT/flow-tv.service" | sudo tee /etc/systemd/system/flow-tv.service >/dev/null

sudo systemctl daemon-reload
sudo systemctl enable flow-tv.service

if compgen -G "$PLAYER_HOME/flow_clips/*.mp4" >/dev/null; then
  sudo systemctl restart flow-tv.service
  echo "Player started. Clips are in $PLAYER_HOME/flow_clips"
else
  echo "Player is enabled and will start on boot."
  echo "Copy *-480.mp4 files into $PLAYER_HOME/flow_clips, then run:"
  echo "  sudo systemctl restart flow-tv.service"
fi

echo "Reboot once so gpu_mem=128 and consoleblank=0 take effect."

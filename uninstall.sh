#!/usr/bin/env bash
# Remove the menu entry, the clock and the virtual environment.
# The config (with the phone PIN) and the tower's own day records stay,
# unless you pass --purge. Nothing in the King's Call folder is touched.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

systemctl --user disable --now kings-tower-clock.service >/dev/null 2>&1 || true
rm -f "${HOME}/.config/systemd/user/kings-tower-clock.service"
systemctl --user daemon-reload >/dev/null 2>&1 || true

rm -f "${HOME}/.local/share/applications/kings-tower.desktop"
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "${HOME}/.local/share/applications" >/dev/null 2>&1 || true
fi

rm -rf "$ROOT/.venv"

if [[ "${1:-}" == "--purge" ]]; then
  rm -rf "${XDG_CONFIG_HOME:-$HOME/.config}/kings-tower"
  rm -rf "${XDG_STATE_HOME:-$HOME/.local/state}/kings-tower"
  echo "Removed the config and the day records too."
else
  echo "Kept the config and day records. Use ./uninstall.sh --purge to remove them."
fi

echo "Kings Tower is removed. The King's Call folder was not touched."

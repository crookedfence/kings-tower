#!/usr/bin/env bash
# One command: virtual environment, menu entry and the background clock.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"
PY="${PYTHON:-python3}"
APT="sudo apt update && sudo apt install -y python3 python3-venv python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-webkit2-4.1"

fail() { echo; echo "Kings Tower install stopped: $1"; echo; exit 1; }

command -v "$PY" >/dev/null 2>&1 || fail "Python 3 is not installed. Run: $APT"
"$PY" - <<'PY' || fail "Python 3.10 or newer is needed."
import sys
raise SystemExit(0 if sys.version_info >= (3, 10) else 1)
PY
"$PY" -c "import venv" >/dev/null 2>&1 || fail "The Python venv module is missing. Run: $APT"

GTK_OK=1
if ! "$PY" - <<'PY' >/dev/null 2>&1
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gtk, WebKit2
PY
then
  GTK_OK=0
  echo "The window needs GTK 3 and WebKit2 for Python."
  echo "The clock and the phone page will still be installed."
  echo "Add the window later with: $APT"
fi

echo "Creating the virtual environment..."
"$PY" -m venv --system-site-packages "$ROOT/.venv"
chmod +x "$ROOT/scripts/kings-tower" "$ROOT/install.sh" "$ROOT/uninstall.sh"

echo "Creating the config on first run..."
"$ROOT/scripts/kings-tower" config >/dev/null

echo "Adding the menu entry..."
mkdir -p "${HOME}/.local/share/applications"
sed "s|__ROOT__|$ROOT|g" "$ROOT/share/kings-tower.desktop.in" \
  > "${HOME}/.local/share/applications/kings-tower.desktop"
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "${HOME}/.local/share/applications" >/dev/null 2>&1 || true
fi

echo "Installing the background clock..."
mkdir -p "${HOME}/.config/systemd/user"
sed "s|__ROOT__|$ROOT|g" "$ROOT/share/kings-tower-clock.service.in" \
  > "${HOME}/.config/systemd/user/kings-tower-clock.service"
if systemctl --user daemon-reload >/dev/null 2>&1; then
  systemctl --user enable --now kings-tower-clock.service >/dev/null 2>&1 \
    && echo "Clock running. Next job:" \
    && "$ROOT/scripts/kings-tower" --check | grep -E "Session|Focus" || true
else
  echo "No user systemd session here. The unit is at:"
  echo "  ${HOME}/.config/systemd/user/kings-tower-clock.service"
  echo "Enable it after your next login with:"
  echo "  systemctl --user enable --now kings-tower-clock.service"
fi

if command -v loginctl >/dev/null 2>&1 && loginctl enable-linger "${USER}" >/dev/null 2>&1; then
  echo "The clock keeps running after you log out, as long as the computer stays on."
else
  echo "The clock runs while you are logged in. To keep it after logout:"
  echo "  loginctl enable-linger ${USER}"
fi

echo
echo "Installed. Start it with:"
echo "  $ROOT/scripts/kings-tower"
if [[ "$GTK_OK" == "1" ]]; then
  echo "Or find Kings Tower in the menu."
else
  echo "The menu entry is there, but the window will not open until GTK is installed."
fi
echo
echo "Demo (sample record, no network, no PIN):"
echo "  $ROOT/scripts/kings-tower --demo"
echo
echo "Tests:"
echo "  $ROOT/scripts/kings-tower --version && python3 -m unittest discover -s tests -t ."

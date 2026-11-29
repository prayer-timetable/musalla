#!/bin/bash
# Install the musalla framebuffer display on a Raspberry Pi. Idempotent.
#
#   sudo ./install.sh
#
# After this the box boots straight into the prayer timetable: no desktop, no
# browser, no X. Press Space on a keyboard plugged into the Pi to change
# settings on the screen itself, or use `musalla-admin` over SSH / the LAN page at
# http://<pi-ip>:8080/ .
#
# The paths can be overridden to rehearse the install into a sandbox:
#   PREFIX=/tmp/x/lib BIN=/tmp/x/bin STATE=/tmp/x/state \
#   CONFIG=/tmp/x/config.json SYSTEMD=/tmp/x/systemd NO_SYSTEMD=1 ./install.sh
set -eu

SRC=$(cd "$(dirname "$0")" && pwd)
PREFIX=${PREFIX:-/usr/local/lib/musalla}
BIN=${BIN:-/usr/local/bin}
STATE=${STATE:-/var/lib/musalla}
CONFIG=${CONFIG:-/etc/musalla/config.json}
SYSTEMD=${SYSTEMD:-/etc/systemd/system}
NO_SYSTEMD=${NO_SYSTEMD:-0}

if [ "$(id -u)" -ne 0 ] && [ "$NO_SYSTEMD" != "1" ]; then
  echo "run as root: sudo $0"
  exit 1
fi

echo "== 1. runtime =="
command -v python3 >/dev/null || { echo "  ERROR: python3 missing"; exit 1; }
if ! python3 -c 'import PIL' 2>/dev/null; then
  echo "  installing python3-pil, fonts-dejavu-core, tzdata"
  apt-get update -qq
  apt-get install -y python3-pil fonts-dejavu-core ca-certificates tzdata
fi
python3 - <<'PY' || exit 1
import sys
try:
    from PIL import Image  # noqa: F401
    from PIL import features
except ImportError:
    sys.exit("  ERROR: Pillow missing (apt install python3-pil)")
print("  Pillow %s, raqm (Arabic shaping): %s"
      % (__import__("PIL").__version__, features.check("raqm")))
PY

echo "== 2. directories =="
install -d -m 755 "$PREFIX" "$PREFIX/app" "$PREFIX/app/fonts" "$PREFIX/data" \
    "$PREFIX/assets" "$STATE" "$(dirname "$CONFIG")" "$BIN" "$(dirname "$SYSTEMD")"

echo "== 3. application =="
install -m 644 "$SRC"/app/*.py "$PREFIX/app/"
install -m 644 "$SRC/VERSION" "$PREFIX/VERSION"
install -m 644 "$SRC"/app/fonts/*.ttf "$PREFIX/app/fonts/"
install -m 644 "$SRC"/data/*.json "$PREFIX/data/"
[ -f "$SRC/app/fonts/OFL.txt" ] && install -m 644 "$SRC/app/fonts/OFL.txt" "$PREFIX/app/fonts/"
[ -f "$SRC/assets/logo.png" ] && install -m 644 "$SRC/assets/logo.png" "$PREFIX/assets/"

for entry in "musalla-ctl:ctl.py" "musalla-admin:tui_admin.py"; do
  name=${entry%%:*}
  script=${entry##*:}
  cat > "$BIN/$name" <<EOF
#!/bin/sh
exec /usr/bin/python3 "$PREFIX/app/$script" "\$@"
EOF
  chmod 755 "$BIN/$name"
done
install -m 755 "$SRC/tools/fb_true.py" "$BIN/musalla-fb-capture"
install -m 755 "$SRC/tools/musalla-update.sh" "$BIN/musalla-update"

echo "== 4. config =="
if [ ! -f "$CONFIG" ]; then
  PYTHONPATH="$PREFIX/app" python3 - <<PY
import json
from config import DEFAULT_PREFS, DEFAULT_SETTINGS
json.dump({"prefs": DEFAULT_PREFS, "settings": DEFAULT_SETTINGS},
          open("$CONFIG", "w"), indent=2)
print("  wrote $CONFIG")
PY
else
  echo "  keeping existing $CONFIG"
fi

if [ "$NO_SYSTEMD" = "1" ]; then
  echo "== 5. systemd skipped (NO_SYSTEMD=1) =="
else
  echo "== 4b. wi-fi =="
if command -v nmcli >/dev/null; then
  echo "  NetworkManager (nmcli) — join from the panel: Space → Tab ×4"
elif command -v wpa_cli >/dev/null; then
  echo "  wpa_cli — join from the panel: Space → Tab ×4"
else
  echo "  NOTE: no nmcli or wpa_cli; the Wi-Fi section will say so"
fi

echo "== 5. systemd =="
  install -m 644 "$SRC/systemd/musalla.service" "$SYSTEMD/musalla.service"
  sed -i "s#/usr/local/lib/musalla/kiosk.py#$PREFIX/app/kiosk.py#" \
      "$SYSTEMD/musalla.service"
  if [ -f "$SRC/systemd/wifi-unblock.service" ]; then
    install -m 644 "$SRC/systemd/wifi-unblock.service" "$SYSTEMD/wifi-unblock.service"
    systemctl enable wifi-unblock.service 2>/dev/null && echo "  wifi-unblock enabled"
  fi
  if [ -f "$SRC/systemd/musalla-wifi-provision.service" ]; then
    install -m 644 "$SRC/systemd/musalla-wifi-provision.service" "$SYSTEMD/musalla-wifi-provision.service"
    install -m 755 "$SRC/tools/musalla-wifi-provision.sh" "$BIN/musalla-wifi-provision"
    systemctl enable musalla-wifi-provision.service 2>/dev/null \
        && echo "  wifi provisioning enabled (optional)"
  fi
  systemctl daemon-reload
  systemctl enable musalla.service

  # Offline (an image being built) there is no PID 1 to talk to: enable only.
  if [ -d /run/systemd/system ]; then RUNNING=1; else RUNNING=0; fi

  echo "== 6. free the framebuffer =="
  for unit in lightdm.service display-manager.service getty@tty1.service; do
    if [ "$RUNNING" = 1 ]; then
      systemctl disable --now "$unit" 2>/dev/null && echo "  disabled $unit" || true
    else
      systemctl disable "$unit" 2>/dev/null && echo "  disabled $unit" || true
    fi
  done
  systemctl set-default multi-user.target 2>/dev/null || true

  if [ "$RUNNING" = 1 ]; then
    echo "== 7. start =="
    systemctl restart musalla.service
    sleep 3
    echo "  service: $(systemctl is-active musalla.service)"
    echo "  frame  : $(test -c /dev/fb0 && echo '/dev/fb0 present' || echo 'NO FRAMEBUFFER')"
    IP=$(hostname -I 2>/dev/null | awk '{print $1}')
    [ -n "${IP:-}" ] && echo "  admin  : http://$IP:8080/"
  else
    echo "== 7. start =="
    echo "  not the running system: units installed and enabled, not started"
  fi
fi

cat <<EOF

Done.  installed into $PREFIX
       version $(cat "$PREFIX/VERSION" 2>/dev/null || echo '?')

Verify from the glass, not from the service:
    sudo musalla-fb-capture            # writes /tmp/true_screen.png
    # scp it off and look at it

Configure:
    Space at the panel             # settings on the screen (keyboard attached)
    sudo musalla-admin                 # SSH TUI
    musalla-ctl status                 # quick check
    musalla-ctl set orientation landscape
    http://<pi-ip>:8080/           # LAN web admin

Logs: journalctl -u musalla -f
Update: sudo musalla-update          # git pull + reinstall
EOF

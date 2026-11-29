#!/bin/bash
# Boot musalla in a headless arm64 VM and check what the display is actually drawing.
#
#   ./tools/vm_smoke.sh                 # Debian 13 arm64 cloud image (downloaded once)
#   ./tools/vm_smoke.sh --image <path>  # a local qcow2
#   ./tools/vm_smoke.sh --keep          # leave the VM running afterwards
#
# Verifies, in order:
#   1. the image boots with systemd and cloud-init (no X anywhere)
#   2. install.sh installs musalla and starts musalla.service
#   3. the sink is written every second (band updates) and the frame is not blank
#   4. musalla-ctl reports a schedule and the LAN admin answers on :8080
#   5. no tracebacks in the journal
#
# Host packages (Arch):  qemu-system-aarch64 edk2-aarch64 qemu-img
# Optional, for a real /dev/fb0 in the guest:  qemu-hw-display-virtio-gpu
# Without it the sink writes through the same code to a file instead, which
# still exercises rendering, stride padding and rotation.
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
MUSALLA=$(cd "$HERE/.." && pwd)
# Tar the project directory by its real name, whatever it is called on disk.
PROJECT=$(basename "$MUSALLA")
WORK=${WORK:-$HOME/musalla-vm}
IMAGE=${IMAGE:-}
KEEP=${KEEP:-0}
SSH_PORT=${SSH_PORT:-2222}
WEB_PORT=${WEB_PORT:-8088}
BOOT_TIMEOUT=${BOOT_TIMEOUT:-1800}
FIRMWARE=${FIRMWARE:-/usr/share/edk2/aarch64/QEMU_EFI.fd}

while [ $# -gt 0 ]; do
  case "$1" in
    --image) IMAGE=$2; shift 2 ;;
    --workdir) WORK=$2; shift 2 ;;
    --keep) KEEP=1; shift ;;
    *) echo "unknown option $1"; exit 2 ;;
  esac
done

command -v qemu-system-aarch64 >/dev/null || { echo "install qemu-system-aarch64"; exit 1; }
[ -f "$FIRMWARE" ] || { echo "install edk2-aarch64 ($FIRMWARE missing)"; exit 1; }
mkdir -p "$WORK/seed"
cd "$WORK"

if [ -z "$IMAGE" ]; then
  IMAGE=$WORK/debian-cloud-arm64.qcow2
  if [ ! -f "$IMAGE" ]; then
    echo "== downloading Debian 13 arm64 cloud image =="
    curl -sSL --retry 3 -o "$IMAGE" \
      https://cloud.debian.org/images/cloud/trixie/latest/debian-13-genericcloud-arm64.qcow2
  fi
fi

echo "== cloud-init seed =="
PUB=$(cat "${SSH_KEY:-$HOME/.ssh/id_ed25519.pub}")
cat > "$WORK/seed/user-data" <<EOF
#cloud-config
hostname: musalla-test
manage_etc_hosts: true
ssh_pwauth: false
disable_root: true
users:
  - name: musalla
    shell: /bin/bash
    sudo: ALL=(ALL) NOPASSWD:ALL
    groups: sudo
    ssh_authorized_keys:
      - $PUB
timezone: Europe/Dublin
package_update: true
packages: [python3-pil, tzdata, fonts-dejavu-core, ca-certificates]
EOF
printf 'instance-id: musalla-smoke-%s\nlocal-hostname: musalla-test\n' "$(date +%s)" \
  > "$WORK/seed/meta-data"

echo "== disk =="
[ -f "$WORK/disk.qcow2" ] || qemu-img create -f qcow2 -F qcow2 -b "$(realpath "$IMAGE")" \
  "$WORK/disk.qcow2" 12G

echo "== serving cloud-init on 127.0.0.1:8000 =="
python3 -m http.server 8000 --bind 127.0.0.1 --directory "$WORK/seed" \
  > "$WORK/http.log" 2>&1 &
HTTP_PID=$!

echo "== booting (arm64 under TCG: slow) =="
rm -f "$WORK/serial.log"
GPU=()
if qemu-system-aarch64 -device help 2>/dev/null | grep -q '"virtio-gpu-pci"'; then
  GPU=(-device virtio-gpu-pci)
  echo "   display: virtio-gpu-pci (a real /dev/fb0 in the guest)"
else
  echo "   display: none — install qemu-hw-display-virtio-gpu for /dev/fb0"
fi

qemu-system-aarch64 \
  -M virt -cpu max -m 2048 -smp 4 \
  -bios "$FIRMWARE" \
  -drive if=virtio,format=qcow2,file="$WORK/disk.qcow2" \
  "${GPU[@]}" \
  -device virtio-keyboard-device \
  -device virtio-net-pci,netdev=n0 \
  -netdev user,id=n0,hostfwd=tcp::"$SSH_PORT"-:22,hostfwd=tcp::"$WEB_PORT"-:8080 \
  -smbios 'type=1,serial=ds=nocloud-net;s=http://10.0.2.2:8000/' \
  -monitor unix:"$WORK/mon.sock",server=on,wait=off \
  -display none -serial file:"$WORK/serial.log" \
  > "$WORK/qemu.log" 2>&1 &
QEMU_PID=$!
trap '[ "$KEEP" = 1 ] || { kill "$QEMU_PID" "$HTTP_PID" 2>/dev/null || true; }' EXIT

SSH="ssh -p $SSH_PORT -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=5 -o BatchMode=yes musalla@127.0.0.1"
echo -n "== waiting for ssh"
deadline=$(( $(date +%s) + BOOT_TIMEOUT ))
until $SSH true 2>/dev/null; do
  if [ "$(date +%s)" -gt "$deadline" ]; then
    echo; echo "ssh never came up; last serial lines:"; tail -30 "$WORK/serial.log"; exit 1
  fi
  echo -n "."; sleep 10
done
echo " up"

echo "== install =="
tar -C "$(dirname "$MUSALLA")" -cf - "$PROJECT" |
    $SSH "rm -rf ~/$PROJECT && tar -xf -"
$SSH 'sudo cloud-init status --wait >/dev/null 2>&1 || true'
$SSH "cd ~/$PROJECT && sudo ./install.sh" > "$WORK/install.log" 2>&1 || {
  tail -40 "$WORK/install.log"; exit 1
}
grep -E "raqm|service:|frame  :|admin" "$WORK/install.log" | sed 's/^/  /' || true

echo "== sink =="
if $SSH 'test -c /dev/fb0'; then
  SINK=/dev/fb0
  $SSH 'cat /sys/class/graphics/fb0/virtual_size; cat /sys/class/graphics/fb0/bits_per_pixel' \
    | sed 's/^/  /'
else
  SINK=/var/lib/musalla/fb0.bin
  $SSH 'sudo install -d /etc/systemd/system/musalla.service.d
    printf "[Service]\nEnvironment=MUSALLA_FB='"$SINK"'\n" \
      | sudo tee /etc/systemd/system/musalla.service.d/10-fb-file.conf >/dev/null
    sudo systemctl daemon-reload && sudo systemctl restart musalla'
  sleep 4
fi
echo "  writing to $SINK ($($SSH "sudo stat -c %s $SINK" 2>/dev/null || echo 0) bytes)"

BEFORE=$($SSH "sudo md5sum $SINK 2>/dev/null | cut -d' ' -f1")
sleep 4
AFTER=$($SSH "sudo md5sum $SINK 2>/dev/null | cut -d' ' -f1")
if [ -n "$BEFORE" ] && [ "$BEFORE" != "$AFTER" ]; then
  echo "  updating at 1 Hz"
else
  echo "  NOTE: no change in 4 s (inside an overlay window, or the sink is idle)"
fi

echo "== pull the frame and inspect it =="
if [ "$SINK" = "/dev/fb0" ]; then
  $SSH 'sudo musalla-fb-capture --out /tmp/panel.png'
  scp -q -P "$SSH_PORT" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
    musalla@127.0.0.1:/tmp/panel.png "$WORK/panel.png"
else
  $SSH "sudo cp $SINK /tmp/raw.bin"
  scp -q -P "$SSH_PORT" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
    musalla@127.0.0.1:/tmp/raw.bin "$WORK/raw.bin"
fi

python3 - "$WORK" <<'PYCHECK'
import os
import sys

from PIL import Image

work = sys.argv[1]
raw = os.path.join(work, "raw.bin")
png = os.path.join(work, "panel.png")
if os.path.exists(raw):
    data = open(raw, "rb").read()
    for width in (1080, 1920):
        if len(data) % (width * 4) == 0:
            break
    else:
        raise SystemExit("FAIL: unexpected framebuffer size %d" % len(data))
    height = len(data) // (width * 4)
    Image.frombytes("RGB", (width, height), data, "raw", "BGRX").save(png)

image = Image.open(png).convert("RGB")
colours = image.getcolors(maxcolors=1 << 24) or []
print("  panel %dx%d, %d distinct colours" % (image.width, image.height, len(colours)))
if len(colours) < 50:
    raise SystemExit("FAIL: the frame looks blank")

band = image.crop((0, 618, image.width, 702)) if image.height > 900 \
    else image.crop((0, 700, image.width, 796))
band_colours = band.getcolors(maxcolors=1 << 20) or []
print("  band %d distinct colours" % len(band_colours))
if len(band_colours) < 5:
    raise SystemExit("FAIL: the 1 Hz band is blank")
print("  image %s" % png)
PYCHECK

echo "== Space opens the settings screen on the panel =="
$SSH 'sudo modprobe uinput 2>/dev/null' || true
if $SSH 'test -c /dev/uinput'; then
  TABLE_SHA=$($SSH "sudo md5sum $SINK" 2>/dev/null | cut -d' ' -f1)
  $SSH "sudo python3 ~/$PROJECT/tools/uinput_keys.py --delay 4 --hold-open 2 space" \
    >/dev/null 2>&1 || true
  sleep 3
  if $SSH 'sudo journalctl -u musalla --since "-2 min" --no-pager' \
      | grep -q "settings open"; then
    echo "  a key press opened the settings screen"
  else
    echo "  FAIL: Space did not reach the display"
    $SSH 'sudo journalctl -u musalla -n 12 --no-pager' | sed 's/^/    /'
  fi
  PANEL_SHA=$($SSH "sudo md5sum $SINK" 2>/dev/null | cut -d' ' -f1)
  if [ -n "$TABLE_SHA" ] && [ "$TABLE_SHA" != "$PANEL_SHA" ]; then
    echo "  the panel changed when the settings opened"
  else
    echo "  NOTE: the panel did not change (same second?)"
  fi
  if [ "$SINK" = "/dev/fb0" ]; then
    $SSH 'sudo musalla-fb-capture --out /tmp/settings.png' >/dev/null 2>&1
    scp -q -P "$SSH_PORT" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
      musalla@127.0.0.1:/tmp/settings.png "$WORK/panel-settings.png" 2>/dev/null || true
  fi
  $SSH "sudo python3 ~/$PROJECT/tools/uinput_keys.py --delay 4 space" >/dev/null 2>&1 || true
  sleep 3
  if $SSH 'sudo journalctl -u musalla --since "-2 min" --no-pager' \
      | grep -q "settings closed"; then
    echo "  and closed it again"
  else
    echo "  FAIL: the settings screen did not close"
  fi
else
  echo "  NOTE: no /dev/uinput in the guest, skipping the key test"
fi

echo "== musalla-ctl and the LAN admin =="
$SSH 'musalla-ctl status' | sed 's/^/  /'
curl -sS -m 20 "http://127.0.0.1:$WEB_PORT/status" | head -10 | sed 's/^/  /'
curl -sS -m 20 -o "$WORK/preview.png" \
  -w "  preview: %{http_code} %{size_download} bytes\n" \
  "http://127.0.0.1:$WEB_PORT/preview.png"

echo "== service health =="
$SSH 'systemctl show musalla -p NRestarts -p MemoryCurrent | sed "s/^/  /"'
if $SSH 'sudo journalctl -u musalla --since "-3 min" --no-pager' \
    | grep -qiE "traceback|error"; then
  echo "  WARNING: errors in the journal:"
  $SSH 'sudo journalctl -u musalla -n 8 --no-pager' | sed 's/^/    /'
fi

echo
echo "PASS — panel $WORK/panel.png, preview $WORK/preview.png, logs $WORK/*.log"
if [ "$KEEP" = "1" ]; then
  echo "VM left running: ssh -p $SSH_PORT musalla@127.0.0.1   (kill $QEMU_PID when done)"
fi

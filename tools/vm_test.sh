#!/bin/bash
# Headless VM rehearsal: boot a Debian/Raspberry-Pi-OS-like guest, install musalla,
# and capture what its framebuffer actually shows.
#
#   sudo pacman -S qemu-system-aarch64 qemu-full   # or qemu-system-arm on Debian
#   ./tools/vm_test.sh /path/to/raspios-lite-arm64.img
#
# Why arm64: the Pi is arm64, so a guest with the same tzdata, Pillow build and
# systemd units is a faithful rehearsal. An x86_64 Debian guest works too and is
# faster, but the framebuffer geometry (1080x1920) is then virtual, not vc4.
set -eu

IMAGE=${1:-}
PORT_SSH=${PORT_SSH:-2222}
PORT_WEB=${PORT_WEB:-8080}
WORK=${WORK:-$HOME/musalla-vm}

if [ -z "$IMAGE" ]; then
  echo "usage: $0 <raspios-lite-arm64.img>"
  echo
  echo "Get one from https://www.raspberrypi.com/software/operating-systems/"
  echo "(Raspberry Pi OS Lite, 64-bit). Unzip it, then pass the .img here."
  exit 1
fi

for tool in qemu-system-aarch64 qemu-img; do
  if ! command -v "$tool" >/dev/null; then
    echo "missing $tool"
    echo "  Arch:   sudo pacman -S qemu-system-aarch64 qemu-img"
    echo "  Debian: sudo apt install qemu-system-arm qemu-utils"
    exit 1
  fi
done

mkdir -p "$WORK"
DISK="$WORK/musalla-test.qcow2"
[ -f "$DISK" ] || qemu-img create -f qcow2 -F raw -b "$(realpath "$IMAGE")" "$DISK" 20G

echo "booting $DISK"
echo "  ssh   -p $PORT_SSH pi@127.0.0.1   (default Raspberry Pi OS password)"
echo "  admin http://127.0.0.1:$PORT_WEB/"
echo
echo "Inside the guest:"
echo "  scp -P $PORT_SSH -r musalla pi@127.0.0.1:~/"
echo "  ssh -p $PORT_SSH pi@127.0.0.1 'cd ~/musalla && sudo ./install.sh'"
echo "  ssh -p $PORT_SSH pi@127.0.0.1 'sudo musalla-fb-capture && cat /tmp/true_screen.png' > $WORK/panel.png"
echo

exec qemu-system-aarch64 \
  -M virt -cpu cortex-a72 -smp 4 -m 2048 \
  -drive if=virtio,format=qcow2,file="$DISK" \
  -device virtio-gpu-pci \
  -device qemu-xhci -device usb-kbd -device usb-tablet \
  -netdev user,id=n0,hostfwd=tcp::"$PORT_SSH"-:22,hostfwd=tcp::"$PORT_WEB"-:8080 \
  -device virtio-net-pci,netdev=n0 \
  -nographic

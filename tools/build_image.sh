#!/bin/bash
# Build a ready-to-burn Raspberry Pi SD-card image with neo installed.
#
#   sudo ./tools/build_image.sh                      # latest Pi OS Lite arm64
#   sudo ./tools/build_image.sh --base 2026-10-06-raspios-trixie-arm64-lite.img.xz
#   sudo ./tools/build_image.sh --out /tmp/neo-pi.img.zip --password 'change me'
#
# It writes the same thing the installer does, plus the bits an unattended box
# needs: a user, SSH (with your key), hostname, no console blanking, Wi-Fi power
# save off, the regulatory domain set, and the display enabled as the only thing
# that runs at boot. The result is a .zip for Raspberry Pi Imager / `dd`.
#
# Runs as root. On an x86_64 host it needs qemu-user-static (binfmt registered);
# on arm64 (or inside the arm64 QEMU box) the chroot is native and much faster.
set -euo pipefail

SRC=$(cd "$(dirname "$0")/.." && pwd)
WORK=${WORK:-/var/tmp/neo-image}
BASE=${BASE:-}
OUT=${OUT:-$SRC/../resources/neo-image/neo-pi.img.zip}
USERNAME=${NEO_USER:-pi}
PASSWORD=${NEO_PASSWORD:-prayer}
HOSTNAME_=${NEO_HOSTNAME:-prayer}
COUNTRY=${NEO_COUNTRY:-IE}
SSH_KEY=${NEO_SSH_KEY:-$HOME/.ssh/id_ed25519.pub}
SHRINK=${SHRINK:-0}
STAGE=latest

say() { printf '\n== %s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

while [ $# -gt 0 ]; do
    case "$1" in
        --base) BASE=$2; shift 2 ;;
        --out) OUT=$2; shift 2 ;;
        --password) PASSWORD=$2; shift 2 ;;
        --user) USERNAME=$2; shift 2 ;;
        --hostname) HOSTNAME_=$2; shift 2 ;;
        --country) COUNTRY=$2; shift 2 ;;
        --ssh-key) SSH_KEY=$2; shift 2 ;;
        --stage) STAGE=$2; shift 2 ;;
        --shrink) SHRINK=1; shift ;;
        --work) WORK=$2; shift 2 ;;
        -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
        *) die "unknown option: $1" ;;
    esac
done

[ "$(id -u)" = 0 ] || die "run as root (it mounts a disk image)"
for tool in curl xz losetup mount chroot zip; do
    command -v "$tool" >/dev/null || die "$tool is missing"
done

mkdir -p "$WORK" "$(dirname "$OUT")"
cd "$WORK"

# ------------------------------------------------------------------ base image
if [ -z "$BASE" ]; then
    say "looking up the latest Raspberry Pi OS Lite (arm64)"
    DIR=$(curl -fsSL "https://downloads.raspberrypi.com/raspios_lite_arm64/images/" |
          grep -oE 'href="[^"/]+/"' | sed 's/href="//; s|/"||' | sort | tail -1)
    [ -n "$DIR" ] || die "could not list the images"
    FILE=$(curl -fsSL "https://downloads.raspberrypi.com/raspios_lite_arm64/images/$DIR/" |
           grep -oE 'href="[^"]+\.img\.xz"' | sed 's/href="//; s/"//' | head -1)
    [ -n "$FILE" ] || die "could not find an .img.xz in $DIR"
    BASE=$WORK/$FILE
    if [ ! -f "$BASE" ]; then
        say "downloading $FILE"
        curl -fL --progress-bar -o "$BASE.part" \
            "https://downloads.raspberrypi.com/raspios_lite_arm64/images/$DIR/$FILE"
        curl -fsSL "https://downloads.raspberrypi.com/raspios_lite_arm64/images/$DIR/$FILE.sha256" \
            -o "$BASE.sha256" || true
        if [ -s "$BASE.sha256" ]; then
            WANT=$(awk '{print $1}' "$BASE.sha256")
            GOT=$(sha256sum "$BASE.part" | awk '{print $1}')
            [ "$WANT" = "$GOT" ] || die "checksum mismatch on the download"
            echo "  sha256 verified"
        fi
        mv "$BASE.part" "$BASE"
    fi
fi
[ -f "$BASE" ] || die "no base image at $BASE"

IMG=$WORK/neo-pi.img
if [ ! -f "$IMG" ] || [ "$BASE" -nt "$IMG" ]; then
    say "unpacking $(basename "$BASE")"
    case "$BASE" in
        *.xz) xz -dc "$BASE" > "$IMG" ;;
        *.zip) unzip -p "$BASE" > "$IMG" ;;
        *.img) cp "$BASE" "$IMG" ;;
        *) die "unsupported base: $BASE" ;;
    esac
fi
chmod 644 "$IMG"

# --------------------------------------------------------------------- mounting
say "mounting"
LOOP=$(losetup --find --show --partscan "$IMG")
BOOT=$WORK/boot
ROOT=$WORK/root
cleanup() {
    set +e
    for target in "$ROOT/dev/pts" "$ROOT/dev" "$ROOT/proc" "$ROOT/sys" \
                  "$ROOT/boot/firmware" "$ROOT"; do
        mountpoint -q "$target" && umount "$target"
    done
    [ -n "${LOOP:-}" ] && losetup -d "$LOOP" 2>/dev/null
    rm -rf "$BOOT" 2>/dev/null
}
trap cleanup EXIT
mkdir -p "$BOOT" "$ROOT"
mount "${LOOP}p1" "$BOOT"
mount "${LOOP}p2" "$ROOT"
mount "$BOOT" "$ROOT/boot/firmware"

say "the image is $(du -h "$IMG" | cut -f1), root $(df -h "$ROOT" | awk 'NR==2{print $2}')"

# ------------------------------------------------------------------ provisioning
say "copying neo in and running the installer (this is the slow part)"
rm -rf "$ROOT/opt/neo-build"
mkdir -p "$ROOT/opt/neo-build"
tar -C "$SRC" -cf - --exclude .git --exclude __pycache__ . |
    tar -C "$ROOT/opt/neo-build" -xf -

mount -t proc proc "$ROOT/proc"
mount --rbind /sys "$ROOT/sys"
mount --rbind /dev "$ROOT/dev"
cp /etc/resolv.conf "$ROOT/etc/resolv.conf"

chroot "$ROOT" /bin/bash -c '
    set -e
    export DEBIAN_FRONTEND=noninteractive
    cd /opt/neo-build
    ./install.sh
'

say "creating the user and the unattended defaults"
HASH=$(chroot "$ROOT" /usr/bin/openssl passwd -6 "$PASSWORD" 2>/dev/null ||
       python3 -c 'import crypt,sys; print(crypt.crypt(sys.argv[1], crypt.mksalt(crypt.METHOD_SHA512)))' "$PASSWORD")
chroot "$ROOT" /bin/bash -c "
    set -e
    if ! id -u '$USERNAME' >/dev/null 2>&1; then
        useradd -m -s /bin/bash -G sudo,adm,dialout,cdrom,audio,video,plugdev,games,users,input,netdev,gpio,i2c,spi '$USERNAME'
    fi
    echo '$USERNAME:$HASH' | chpasswd -e
    mkdir -p /home/$USERNAME/.ssh
"
if [ -n "$SSH_KEY" ] && [ -f "$SSH_KEY" ]; then
    install -m 600 -o 1000 -g 1000 "$SSH_KEY" "$ROOT/home/$USERNAME/.ssh/authorized_keys" \
        2>/dev/null || {
        install -m 600 "$SSH_KEY" "$ROOT/home/$USERNAME/.ssh/authorized_keys"
        UIDNUM=$(chroot "$ROOT" id -u "$USERNAME")
        GIDNUM=$(chroot "$ROOT" id -g "$USERNAME")
        chown -R "$UIDNUM:$GIDNUM" "$ROOT/home/$USERNAME/.ssh"
    }
    echo "  ssh key installed for $USERNAME"
fi

printf '%s\n' "$HOSTNAME_" > "$ROOT/etc/hostname"
sed -i "s/^127.0.1.1.*/127.0.1.1\t$HOSTNAME_/" "$ROOT/etc/hosts"

# SSH on, key and password (the LAN is the intended network).
chroot "$ROOT" systemctl enable ssh >/dev/null 2>&1 || true
: > "$BOOT/ssh"
chmod 644 "$BOOT/ssh"

# Wi-Fi: regulatory domain, no power saving (a hall screen is always up).
chroot "$ROOT" /bin/bash -c "raspi-config nonint do_wifi_country '$COUNTRY'" \
    >/dev/null 2>&1 || true
cat > "$ROOT/etc/NetworkManager/conf.d/99-neo.conf" <<'EOF'
# Always-on display: do not let the radio sleep, and keep a leased address.
[connection]
wifi.powersave = 2
EOF

# No console blanking; the framebuffer must stay up overnight.
CMDLINE=$BOOT/cmdline.txt
if [ -f "$CMDLINE" ] && ! grep -q 'consoleblank=0' "$CMDLINE"; then
    sed -i '1 s/$/ consoleblank=0/' "$CMDLINE"
fi
if [ -f "$BOOT/config.txt" ] && ! grep -q '^disable_splash=1' "$BOOT/config.txt"; then
    printf '\n# neo kiosk\ndisable_splash=1\nboot_delay=0\n' >> "$BOOT/config.txt"
fi

# A template for the headless Wi-Fi file, next to the boot partition's own
# files. Copy it to neo-wifi.txt and edit it on any PC before first boot.
cat > "$BOOT/neo-wifi.txt.example" <<'EOF'
# Rename this file to neo-wifi.txt to have the first boot join this network.
# Works with a screen and no keyboard; the panel can also do it later
# (Space -> Tab x4) or you can use neo-admin over SSH.
ssid=MasjidGuest
password=
EOF

# A fresh identity on first boot.
chroot "$ROOT" /bin/bash -c 'rm -f /etc/ssh/ssh_host_*; : > /etc/machine-id' || true

say "cleaning up"
rm -rf "$ROOT/opt/neo-build" "$ROOT/var/lib/apt/lists/"*
chroot "$ROOT" apt-get clean >/dev/null 2>&1 || true

if [ "$SHRINK" = 1 ]; then
    say "shrinking the root filesystem"
    e2fsck -f -y "${LOOP}p2" >/dev/null || true
    resize2fs -M "${LOOP}p2"
fi

say "unmounting"
cleanup
trap - EXIT

# ------------------------------------------------------------------- compressing
say "compressing (this takes a while under emulation)"
rm -f "$OUT"
if [ "${OUT##*.}" = "zip" ]; then
    zip -1 -q -j "$OUT" "$IMG"
else
    XZ_OPT="-T0 -6" xz -c "$IMG" > "$OUT"
fi
sha256sum "$(basename "$OUT")" > "$OUT.sha256" 2>/dev/null ||
    (cd "$(dirname "$OUT")" && sha256sum "$(basename "$OUT")" > "$(basename "$OUT").sha256")

say "done"
printf '  image : %s (%s)\n' "$OUT" "$(du -h "$OUT" | cut -f1)"
printf '  sha256: %s\n' "$(cut -d' ' -f1 "$OUT.sha256")"
printf '  user  : %s  password: %s\n' "$USERNAME" "$PASSWORD"
printf '\n  Burn it:\n    Raspberry Pi Imager → "Use custom" → %s\n' "$OUT"
printf '    or: xz -dc %s | sudo dd of=/dev/sdX bs=4M status=progress conv=fsync\n' "$OUT"
printf '\n  Wi-Fi without a keyboard: put neo-wifi.txt (ssid=/password=) on the\n'
printf '  boot partition before first boot.\n'

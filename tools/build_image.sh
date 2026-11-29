#!/bin/bash
# Build a ready-to-burn Raspberry Pi SD-card image with musalla installed.
#
#   sudo ./tools/build_image.sh                      # latest Pi OS Lite arm64
#   sudo ./tools/build_image.sh --base 2026-10-06-raspios-trixie-arm64-lite.img.xz
#   sudo ./tools/build_image.sh --out /tmp/musalla-pi.img.zip --password 'change me'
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
WORK=${WORK:-/var/tmp/musalla-image}
BASE=${BASE:-}
OUT=${OUT:-$SRC/../resources/musalla-image/musalla-pi.img.zip}
USERNAME=${MUSALLA_USER:-pi}
PASSWORD=${MUSALLA_PASSWORD:-prayer}
HOSTNAME_=${MUSALLA_HOSTNAME:-musalla}
COUNTRY=${MUSALLA_COUNTRY:-IE}
# Password login is the shipped way in; a key is opt-in with --ssh-key.
SSH_KEY=${MUSALLA_SSH_KEY:-}
SHRINK=${SHRINK:-0}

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
        --no-ssh-key) SSH_KEY=""; shift ;;
        --shrink) SHRINK=1; shift ;;
        --work) WORK=$2; shift 2 ;;
        -h|--help) sed -n '2,18p' "$0"; exit 0 ;;
        *) die "unknown option: $1" ;;
    esac
done

[ "$(id -u)" = 0 ] || die "run as root (it mounts a disk image)"
for tool in curl xz losetup mount umount chroot zip; do
    command -v "$tool" >/dev/null || die "$tool is missing"
done

mkdir -p "$WORK" "$(dirname "$OUT")"
cd "$WORK"

IMG=$WORK/musalla-pi.img
BOOT=$WORK/boot
ROOT=$WORK/root
LOOP=""

# ------------------------------------------------------------------- safety net

cleanup() {
    set +e
    sync
    umount "$ROOT/boot/firmware" 2>/dev/null
    umount -R "$ROOT" 2>/dev/null
    umount "$BOOT" 2>/dev/null
    if mountpoint -q "$ROOT" || mountpoint -q "$BOOT"; then
        umount -l -R "$ROOT" 2>/dev/null
        umount -l "$BOOT" 2>/dev/null
        sleep 1
    fi
    [ -n "$LOOP" ] && losetup -d "$LOOP" 2>/dev/null
    rmdir "$ROOT" "$BOOT" 2>/dev/null
    set -e
}

assert_clean() {
    mountpoint -q "$ROOT" && die "$ROOT is still mounted; refusing to continue"
    mountpoint -q "$BOOT" && die "$BOOT is still mounted; refusing to continue"
    if losetup -a | grep -qF "$IMG"; then
        die "a loop device is still attached to $IMG; refusing to continue"
    fi
}

# A previous run that died badly leaves the image attached; detach it rather
# than stacking a second loop on the same file.
if losetup -a | grep -qF "$IMG"; then
    say "detaching a loop device left over from an earlier run"
    losetup -a | grep -F "$IMG" | cut -d: -f1 | while read -r dev; do
        umount -l -R "$ROOT" 2>/dev/null || true
        umount -l "$BOOT" 2>/dev/null || true
        losetup -d "$dev" 2>/dev/null || true
    done
fi
rm -rf "$ROOT" "$BOOT"
mkdir -p "$ROOT" "$BOOT"
trap cleanup EXIT

# ------------------------------------------------------------------ base image
if [ -z "$BASE" ]; then
    say "looking up the latest Raspberry Pi OS Lite (arm64)"
    DIR=$(curl -fsSL --retry 3 --retry-delay 2 \
          "https://downloads.raspberrypi.com/raspios_lite_arm64/images/" |
          grep -oE 'href="[^"/]+/"' | sed 's/href="//; s|/"||' | sort | tail -1)
    [ -n "$DIR" ] || die "could not list the images"
    FILE=$(curl -fsSL --retry 3 --retry-delay 2 \
           "https://downloads.raspberrypi.com/raspios_lite_arm64/images/$DIR/" |
           grep -oE 'href="[^"]+\.img\.xz"' | sed 's/href="//; s/"//' | head -1)
    [ -n "$FILE" ] || die "could not find an .img.xz in $DIR"
    BASE=$WORK/$FILE
    if [ ! -f "$BASE" ]; then
        say "downloading $FILE"
        curl -fL --retry 3 --retry-delay 3 --progress-bar -o "$BASE.part" \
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

if [ ! -f "$IMG" ] || [ "$BASE" -nt "$IMG" ]; then
    say "unpacking $(basename "$BASE")"
    case "$BASE" in
        *.xz) xz -dc "$BASE" > "$IMG" ;;
        *.zip) unzip -p "$BASE" > "$IMG" ;;
        *.img) cp "$BASE" "$IMG" ;;
        *) die "unsupported base: $BASE" ;;
    esac
else
    say "reusing the unpacked image"
fi
chmod 644 "$IMG"
assert_clean

# --------------------------------------------------------------------- mounting
say "mounting"
LOOP=$(losetup --find --show --partscan "$IMG")
mount "${LOOP}p1" "$BOOT"
mount "${LOOP}p2" "$ROOT"
# The boot partition is already mounted at $BOOT; a second mount of a directory
# needs --bind (mounting it twice by device is not allowed), and the recursive
# binds must not leak unmounts back to the host.
mount --bind "$BOOT" "$ROOT/boot/firmware"
mount -t proc proc "$ROOT/proc"
mount --rbind --make-rslave /sys "$ROOT/sys"
mount --rbind --make-rslave /dev "$ROOT/dev"

say "the image is $(du -h "$IMG" | cut -f1), root $(df -h "$ROOT" | awk 'NR==2{print $2}')"

# ------------------------------------------------------------------ provisioning
say "copying musalla in and running the installer (this is the slow part)"
rm -rf "$ROOT/opt/musalla-build"
mkdir -p "$ROOT/opt/musalla-build"
tar -C "$SRC" -cf - --exclude .git --exclude __pycache__ . |
    tar -C "$ROOT/opt/musalla-build" -xf -
cp /etc/resolv.conf "$ROOT/etc/resolv.conf"

chroot "$ROOT" /bin/bash -c '
    set -e
    export DEBIAN_FRONTEND=noninteractive
    cd /opt/musalla-build
    ./install.sh
'

say "creating the user and the unattended defaults"
HASH=$(chroot "$ROOT" /usr/bin/openssl passwd -6 "$PASSWORD")
chroot "$ROOT" /bin/bash -c "
    set -e
    if ! id -u '$USERNAME' >/dev/null 2>&1; then
        useradd -m -s /bin/bash -G sudo,adm,dialout,cdrom,audio,video,plugdev,games,users,input,netdev,gpio,i2c,spi '$USERNAME'
    fi
    echo '$USERNAME:$HASH' | chpasswd -e
    mkdir -p /home/$USERNAME/.ssh
"
if [ -n "$SSH_KEY" ]; then
    [ -f "$SSH_KEY" ] || die "no such key: $SSH_KEY"
    install -m 600 "$SSH_KEY" "$ROOT/home/$USERNAME/.ssh/authorized_keys"
    UIDNUM=$(chroot "$ROOT" id -u "$USERNAME")
    GIDNUM=$(chroot "$ROOT" id -g "$USERNAME")
    chown -R "$UIDNUM:$GIDNUM" "$ROOT/home/$USERNAME/.ssh"
    echo "  ssh key installed for $USERNAME"
else
    rmdir "$ROOT/home/$USERNAME/.ssh" 2>/dev/null || true
    echo "  no ssh key: SSH uses the password"
fi

# Say it explicitly rather than relying on the sshd default, which a later
# drop-in could change: the box is administered with user/password on the LAN.
install -d -m 755 "$ROOT/etc/ssh/sshd_config.d"
cat > "$ROOT/etc/ssh/sshd_config.d/10-musalla.conf" <<'EOF'
# musalla ships user/password for the LAN. Once you have your own key in
# ~/.ssh/authorized_keys, set PasswordAuthentication to no.
PasswordAuthentication yes
EOF

printf '%s\n' "$HOSTNAME_" > "$ROOT/etc/hostname"
sed -i "s/^127.0.1.1.*/127.0.1.1\t$HOSTNAME_/" "$ROOT/etc/hosts"

chroot "$ROOT" systemctl enable ssh >/dev/null 2>&1 || true
: > "$BOOT/ssh"

# Wi-Fi: regulatory domain, no power saving (a hall screen is always up).
chroot "$ROOT" /bin/bash -c "raspi-config nonint do_wifi_country '$COUNTRY'" \
    >/dev/null 2>&1 || true
cat > "$ROOT/etc/NetworkManager/conf.d/99-musalla.conf" <<'EOF'
# Always-on display: do not let the radio sleep.
[connection]
wifi.powersave = 2
EOF

# No console blanking; the framebuffer must stay up overnight.
CMDLINE=$BOOT/cmdline.txt
if [ -f "$CMDLINE" ] && ! grep -q 'consoleblank=0' "$CMDLINE"; then
    sed -i '1 s/$/ consoleblank=0/' "$CMDLINE"
fi
if [ -f "$BOOT/config.txt" ] && ! grep -q '^disable_splash=1' "$BOOT/config.txt"; then
    printf '\n# musalla kiosk\ndisable_splash=1\nboot_delay=0\n' >> "$BOOT/config.txt"
fi

# A template for the headless Wi-Fi file, next to the boot partition's own
# files. Copy it to musalla-wifi.txt and edit it on any PC before first boot.
cat > "$BOOT/musalla-wifi.txt.example" <<'EOF'
# Rename this file to musalla-wifi.txt to have the first boot join this network.
# Works with a screen and no keyboard; the panel can also do it later
# (Space -> Tab x4) or you can use musalla-admin over SSH.
ssid=MasjidGuest
password=
EOF

# A fresh identity on first boot.
chroot "$ROOT" /bin/bash -c 'rm -f /etc/ssh/ssh_host_*; : > /etc/machine-id' || true

say "cleaning up"
rm -rf "$ROOT/opt/musalla-build" "$ROOT/var/lib/apt/lists/"*
chroot "$ROOT" apt-get clean >/dev/null 2>&1 || true

if [ "$SHRINK" = 1 ]; then
    say "shrinking the root filesystem"
    e2fsck -f -y "${LOOP}p2" >/dev/null || true
    resize2fs -M "${LOOP}p2"
fi

say "unmounting"
cleanup
trap - EXIT
assert_clean

# ------------------------------------------------------------------ verification
# The image is a deliverable: prove the important pieces are in it before
# calling it done (a mounted-while-zipped image is exactly what this catches).
say "verifying the image"
VLOOP=$(losetup --find --show --partscan --read-only "$IMG")
VROOT=$WORK/verify
VBOOT=$WORK/verify-boot
mkdir -p "$VROOT" "$VBOOT"

verify_cleanup() {
    set +e
    umount "$VBOOT" 2>/dev/null
    umount "$VROOT" 2>/dev/null
    losetup -d "$VLOOP" 2>/dev/null
    rmdir "$VBOOT" "$VROOT" 2>/dev/null
    set -e
}
trap verify_cleanup EXIT

# Both partitions: the boot files live on p1, and checking them through the
# mounted root used to work only because the image happened to stay mounted.
mount -o ro "${VLOOP}p2" "$VROOT"
mount -o ro "${VLOOP}p1" "$VBOOT"

MISSING=""
want() {
    # -L as well as -e: `systemctl enable` writes an absolute symlink, which
    # does not resolve from the image mounted at a temporary path.
    [ -e "$1" ] || [ -L "$1" ] || MISSING="$MISSING $1"
}
want "$VROOT/usr/local/lib/musalla/app/kiosk.py"
want "$VROOT/usr/local/lib/musalla/app/wifi.py"
want "$VROOT/usr/local/lib/musalla/app/fonts/Lato-Black.ttf"
want "$VROOT/usr/local/bin/musalla-ctl"
want "$VROOT/usr/local/bin/musalla-admin"
want "$VROOT/usr/local/bin/musalla-wifi-provision"
want "$VROOT/etc/systemd/system/musalla.service"
want "$VROOT/etc/systemd/system/musalla-wifi-provision.service"
want "$VROOT/etc/systemd/system/multi-user.target.wants/musalla.service"
want "$VROOT/etc/musalla/config.json"
want "$VROOT/etc/NetworkManager/conf.d/99-musalla.conf"
want "$VROOT/etc/ssh/sshd_config.d/10-musalla.conf"
[ -n "$SSH_KEY" ] && want "$VROOT/home/$USERNAME/.ssh/authorized_keys"
grep -q "^$USERNAME:" "$VROOT/etc/passwd" || MISSING="$MISSING passwd:$USERNAME"
[ "$(cat "$VROOT/etc/hostname")" = "$HOSTNAME_" ] || MISSING="$MISSING hostname"
grep -q consoleblank=0 "$VBOOT/cmdline.txt" || MISSING="$MISSING consoleblank"
grep -q disable_splash=1 "$VBOOT/config.txt" || MISSING="$MISSING disable_splash"
want "$VBOOT/ssh"
want "$VBOOT/musalla-wifi.txt.example"
[ -x "$VROOT/usr/bin/python3" ] || MISSING="$MISSING python3"

verify_cleanup
trap - EXIT
assert_clean
[ -z "$MISSING" ] || die "the image is missing:$MISSING"
echo "  everything musalla needs is in the image"

# ------------------------------------------------------------------- compressing
say "compressing (this takes a while under emulation)"
rm -f "$OUT"
case "$OUT" in
    *.zip) zip -1 -q -j "$OUT" "$IMG" ;;
    *) XZ_OPT="-T0 -6" xz -c "$IMG" > "$OUT" ;;
esac
(cd "$(dirname "$OUT")" && sha256sum "$(basename "$OUT")" > "$(basename "$OUT").sha256")

say "done"
printf '  image : %s (%s)\n' "$OUT" "$(du -h "$OUT" | cut -f1)"
printf '  sha256: %s\n' "$(cut -d' ' -f1 "$OUT.sha256")"
printf '  user  : %s  password: %s\n' "$USERNAME" "$PASSWORD"
printf '\n  Burn it:\n    Raspberry Pi Imager → "Use custom" → %s\n' "$OUT"
printf '    or: xz -dc %s | sudo dd of=/dev/sdX bs=4M status=progress conv=fsync\n' "$OUT"
printf '\n  Wi-Fi without a keyboard: put musalla-wifi.txt (ssid=/password=) on the\n'
printf '  boot partition before first boot.\n'

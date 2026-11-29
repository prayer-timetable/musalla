#!/bin/sh
# Join the Wi-Fi network named in a file on the boot partition, once.
#
# The panel has a Wi-Fi screen (Space → Tab ×4), but a masjid install may have
# a screen and no keyboard. Put a file on the FAT boot partition — editable from
# any PC — and the first boot joins it, no keyboard needed:
#
#   /boot/firmware/musalla-wifi.txt
#   ssid=MasjidGuest
#   password=secret
#
# An open network needs only `ssid=`. The file is renamed to
# musalla-wifi.txt.done after a successful join, so it is tried once; delete the
# .done file to make it run again. When the file is absent or the join fails,
# the display carries on offline (the timetable is bundled).
set -eu

BOOT=${MUSALLA_BOOT:-/boot/firmware}
FILE="$BOOT/musalla-wifi.txt"

[ -f "$FILE" ] || exit 0

field() {
    sed -n "s/^[[:space:]]*$1[[:space:]]*=[[:space:]]*//p" "$FILE" | head -1 |
        sed 's/[[:space:]]*$//'
}

SSID=$(field ssid)
PASSWORD=$(field password)
if [ -z "$SSID" ]; then
    echo "musalla-wifi: no ssid= in $FILE" >&2
    exit 0
fi

# Wait for the radio and for NetworkManager, which are not always ready at the
# moment this unit runs.
for _ in $(seq 1 30); do
    if command -v nmcli >/dev/null 2>&1 && nmcli -t -f RUNNING general 2>/dev/null |
        grep -q running; then
        break
    fi
    sleep 2
done

if ! command -v nmcli >/dev/null 2>&1; then
    echo "musalla-wifi: nmcli not installed; leaving $FILE in place" >&2
    exit 0
fi

echo "musalla-wifi: joining '$SSID'"
if [ -n "$PASSWORD" ]; then
    set -- password "$PASSWORD"
else
    set --
fi

if nmcli --wait 45 device wifi connect -- "$SSID" "$@"; then
    mv "$FILE" "$FILE.done"
    echo "musalla-wifi: joined '$SSID'"
else
    echo "musalla-wifi: could not join '$SSID'; join from the panel instead" >&2
    exit 0        # a boot problem here must not block the display
fi

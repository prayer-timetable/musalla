#!/usr/bin/env python3
"""Type into a virtual keyboard (uinput) — for testing the panel with no hardware.

On the Pi a USB keyboard is already a `/dev/input/event*` device, so this script
is only needed where there is no physical keyboard: the QEMU rehearsal box, or a
laptop whose panel is being tested from the same machine.

    sudo modprobe uinput
    sudo python3 tools/uinput_keys.py space
    sudo python3 tools/uinput_keys.py --delay 4 down,down,right
    sudo python3 tools/uinput_keys.py --hold-open 8 space    # keep it visible

The virtual device advertises the same keys the display cares about (letters,
digits, arrows, Enter, Esc, Space), so `app/keys.py` treats it exactly like a
real keyboard. It is created, left in place for `--delay` seconds (the display
rescans for keyboards every 2 s), then the keys are pressed and it is removed.

Exit codes: 0 ok, 2 /dev/uinput missing (run `modprobe uinput` as root).
"""
import argparse
import fcntl
import os
import struct
import sys
import time

UI_SET_EVBIT = 0x40045564
UI_SET_KEYBIT = 0x40045565
UI_DEV_CREATE = 0x5501
UI_DEV_DESTROY = 0x5502

EV_SYN, EV_KEY = 0, 1
SYN_REPORT = 0

# The keys the panel uses, plus the digits (text fields).
KEYS = {
    "esc": 1, "1": 2, "2": 3, "3": 4, "4": 5, "5": 6, "6": 7, "7": 8, "8": 9,
    "9": 10, "0": 11, "-": 12, "=": 13, "backspace": 14, "tab": 15,
    "q": 16, "w": 17, "e": 18, "r": 19, "t": 20, "y": 21, "u": 22, "i": 23,
    "o": 24, "p": 25, "[": 26, "]": 27, "enter": 28,
    "a": 30, "s": 31, "d": 32, "f": 33, "g": 34, "h": 35, "j": 36, "k": 37,
    "l": 38, ";": 39, "'": 40, "`": 41, "\\": 43,
    "z": 44, "x": 45, "c": 46, "v": 47, "b": 48, "n": 49, "m": 50,
    ",": 51, ".": 52, "/": 53, "space": 57,
    "home": 102, "up": 103, "pageup": 104, "left": 105, "right": 106,
    "end": 107, "down": 108, "pagedown": 109, "insert": 110, "delete": 111,
}

EVENT = struct.Struct("llHHi")


def emit(fd, kind, code, value):
    now = time.time()
    event = EVENT.pack(int(now), int((now % 1) * 1e6), kind, code, value)
    os.write(fd, event)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("keys", help="comma-separated names: space, down, right, a …")
    ap.add_argument("--delay", type=float, default=3.5,
                    help="seconds to wait after creating the device (default 3.5)")
    ap.add_argument("--gap", type=float, default=0.25, help="pause between keys")
    ap.add_argument("--hold", type=float, default=0.08, help="key hold time")
    ap.add_argument("--hold-open", type=float, default=1.0,
                    help="seconds to keep the device after the last key")
    args = ap.parse_args()

    if not os.path.exists("/dev/uinput"):
        sys.exit("no /dev/uinput — run `sudo modprobe uinput` first")

    names = [item.strip() for item in args.keys.split(",") if item.strip()]
    unknown = [name for name in names if name not in KEYS]
    if unknown:
        sys.exit("unknown key(s): %s" % ", ".join(unknown))

    fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
    fcntl.ioctl(fd, UI_SET_EVBIT, EV_KEY)
    # A real keyboard advertises a full keymap, not just the keys being typed;
    # the display filters on KEY_SPACE, so declare everything it understands.
    for code in sorted(set(KEYS.values())):
        fcntl.ioctl(fd, UI_SET_KEYBIT, code)

    # uinput_user_dev: name[80], input_id, ff_effects_max, absmax/min/fuzz/flat
    setup = struct.pack("80sHHHHI", b"musalla-test-keyboard", 0x03, 0x1234, 0x5678,
                        1, 0)
    setup += b"\0" * (4 * 64 * 4)
    os.write(fd, setup)
    fcntl.ioctl(fd, UI_DEV_CREATE)

    try:
        time.sleep(max(0.0, args.delay))
        for name in names:
            code = KEYS[name]
            emit(fd, EV_KEY, code, 1)
            emit(fd, EV_SYN, SYN_REPORT, 0)
            time.sleep(max(0.01, args.hold))
            emit(fd, EV_KEY, code, 0)
            emit(fd, EV_SYN, SYN_REPORT, 0)
            time.sleep(max(0.0, args.gap))
        time.sleep(max(0.0, args.hold_open))
    finally:
        try:
            fcntl.ioctl(fd, UI_DEV_DESTROY)
        except OSError:
            pass
        os.close(fd)
    print("typed: %s" % ", ".join(names))
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Keyboard input for the panel, read straight from /dev/input/event*.

The display runs on the framebuffer and owns no terminal, so there is nothing to
type into: `musalla-admin` (curses) can only be used over SSH. A USB keyboard
plugged into the Pi is readable as an evdev device, so the display itself can
respond to a key — Space opens the settings screen (see `settings_panel.py`).

    reader = KeyReader()
    reader.poll(1.0)      # ['space']   (blocks up to a second)
    reader.describe()     # 'QEMU USB Keyboard (/dev/input/event3)'

Mice and power buttons also emit EV_KEY, so a device only counts as a keyboard
when it reports both KEY_SPACE and KEY_A. Key presses are reported by name;
modifiers are applied (Shift+1 -> '!', Shift+a -> 'A') so text fields work.
"""
import errno
import fcntl
import glob
import os
import select
import struct
import time

EV_KEY = 1
EV_SYN = 0

# struct input_event: two time fields, then type, code, value.
_EVENT = struct.Struct("llHHi")
_FMT, _SIZE = _EVENT.format, _EVENT.size

# Linux keycodes -> names the panel understands.
_NAMES = {
    1: "esc", 2: "1", 3: "2", 4: "3", 5: "4", 6: "5", 7: "6", 8: "7",
    9: "8", 10: "9", 11: "0", 12: "-", 13: "=", 14: "backspace", 15: "tab",
    16: "q", 17: "w", 18: "e", 19: "r", 20: "t", 21: "y", 22: "u", 23: "i",
    24: "o", 25: "p", 26: "[", 27: "]", 28: "enter", 30: "a", 31: "s",
    32: "d", 33: "f", 34: "g", 35: "h", 36: "j", 37: "k", 38: "l",
    39: ";", 40: "'", 41: "`", 43: "\\", 44: "z", 45: "x", 46: "c", 47: "v",
    48: "b", 49: "n", 50: "m", 51: ",", 52: ".", 53: "/", 57: "space",
    96: "enter", 102: "home", 103: "up", 104: "pageup", 105: "left",
    106: "right", 107: "end", 108: "down", 109: "pagedown", 110: "insert",
    111: "delete",
}

_SHIFTED = {
    "1": "!", "2": "@", "3": "#", "4": "$", "5": "%", "6": "^", "7": "&",
    "8": "*", "9": "(", "0": ")", ";": ":", "'": '"', "/": "?", ".": ">",
    ",": "<", "-": "_", "=": "+", "`": "~", "[": "{", "]": "}", "\\": "|",
}

_SHIFT = (42, 54)
_IGNORE = (29, 97, 56, 100, 125, 126, 58)   # ctrl, alt, meta, caps
_KEY_SPACE = 57

_DEVICES = "/dev/input/event*"


def _bits(fd, event_type, length=96):
    """EVIOCGBIT: which codes does this device report for `event_type`?"""
    buf = bytearray(length)
    request = (2 << 30) | (length << 16) | (0x45 << 8) | (0x20 + event_type)
    try:
        fcntl.ioctl(fd, request, buf, True)
    except OSError:
        return None
    return buf


def _has(bits, code):
    return bool(bits and code // 8 < len(bits) and bits[code // 8] & (1 << (code % 8)))


def _name(fd):
    buf = bytearray(256)
    request = (2 << 30) | (256 << 16) | (0x45 << 8) | 0x06      # EVIOCGNAME
    try:
        fcntl.ioctl(fd, request, buf, True)
    except OSError:
        return ""
    return bytes(buf).split(b"\0", 1)[0].decode("utf-8", "replace")


class KeyReader:
    def __init__(self, pattern=_DEVICES):
        self.pattern = pattern
        self.shift = False
        self._devices = []      # (fd, path, name)
        self._python_error = None
        self._last_scan = 0.0
        self._scan()

    # --------------------------------------------------------------- devices

    def _scan(self):
        self._last_scan = time.time()
        for path in sorted(glob.glob(self.pattern)):
            if any(entry[1] == path for entry in self._devices):
                continue
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            except OSError:
                continue
            keys = _bits(fd, EV_KEY)
            if not _has(keys, _KEY_SPACE):
                os.close(fd)                     # a mouse, a button, a power key
                continue
            self._devices.append((fd, path, _name(fd)))

    def _forget(self, fd):
        for entry in list(self._devices):
            if entry[0] == fd:
                self._devices.remove(entry)
                try:
                    os.close(fd)
                except OSError:
                    pass

    def describe(self):
        return ", ".join("%s (%s)" % (name or "keyboard", path)
                         for _fd, path, name in self._devices)

    @property
    def attached(self):
        return bool(self._devices)

    # ------------------------------------------------------------------ input

    def poll(self, timeout=0.0):
        """Return the key names pressed within `timeout` seconds."""
        if not self._devices:
            # Hot-plug: look again now and then, but never spin.
            if time.time() - self._last_scan > 2.0:
                self._scan()
            if not self._devices:
                if timeout:
                    time.sleep(timeout)
                return []

        try:
            ready, _, _ = select.select([fd for fd, _p, _n in self._devices], [], [], timeout)
        except OSError:
            return []

        names = []
        for fd in ready:
            try:
                chunk = os.read(fd, _SIZE * 64)
            except OSError as exc:
                if exc.errno in (errno.ENODEV, errno.EIO, errno.EAGAIN):
                    if exc.errno != errno.EAGAIN:
                        self._forget(fd)
                continue
            for offset in range(0, len(chunk) - _SIZE + 1, _SIZE):
                _sec, _usec, kind, code, value = _EVENT.unpack_from(chunk, offset)
                if kind == EV_SYN:
                    continue
                if kind == EV_KEY:
                    names.extend(self._translate(code, value))
        return names

    def _translate(self, code, value):
        if code in _SHIFT:
            self.shift = bool(value)
            return []
        if code in _IGNORE or value != 1:       # key press only, no repeats
            return []
        name = _NAMES.get(code)
        if not name:
            return []
        if self.shift and len(name) == 1:
            name = _SHIFTED.get(name, name.upper())
        return [name]

    def close(self):
        for fd, _path, _name_ in list(self._devices):
            self._forget(fd)

"""Configuration: one JSON file, live reloaded, with online settings sync.

Layout mirrors the Flutter app's two Hive boxes: `prefs` (screen/preferences) and
`settings` (jamaah, hijri, jumu'ah). Defaults and legacy-key handling match
`lib/store/box/settings.dart` and `apiPod.dart`.
"""
import json
import os
import tempfile
import threading
import time
import urllib.request

ETC_PATH = "/etc/prayer-times-neo/config.json"
USER_PATH = os.path.expanduser("~/.config/prayer-times-neo/config.json")

DEFAULT_PREFS = {
    "theme": 0,
    "orgName": "",
    "city": "dublin",
    "locale": "english",
    "online": False,
    "url": "http://127.0.0.1/",
    "showMobileMessage": True,
    "prePrayerCountdown": False,
    "extraOverlayLanguages": False,
    "powerSave": False,
    "powerSaveAfterIsha": 30,
    "powerSaveBeforeFajr": 30,
    "orientation": "portrait",      # portrait | landscape | auto
    "rotation": 0,                  # 0 | 90 | 180 | 270 (clockwise)
    "webAdmin": True,
    "webPort": 8080,
}

DEFAULT_SETTINGS = {
    "hijriOffset": 0,
    "noJamaah": False,
    "jummuahTime": [13, 15],
    "jummuahTime2": [14, 0],
    "jummuahMinutes": 45,
    "taraweehTime": [22, 15],
    "jamaahPerPrayer": [False, False, False, False, False, False],
    "jamaahMethods": ["afterthis", "", "afterthis", "afterthis", "afterthis", "afterthis"],
    "jamaahOffsets": [[0, 5], [0, 0], [0, 5], [0, 5], [0, 5], [0, 5]],
    "joinMaghrib": False,
    "joinDhuhr": False,
    "jummuah1Enabled": False,
    "jummuah2Enabled": False,
    "fetchedTime": "2024-01-01T00:00:00",
}

# Presets are only a convenience for the "Server URL" field: whatever publishes
# a `PrayerSettings` JSON (see README → Data). Add your masjid's endpoint here.
PRESETS = [
    {"name": "Local", "url": "http://127.0.0.1/"},
    {"name": "ICCI", "url": "https://islamireland.ie/api/app/"},
    {"name": "IFI", "url": "https://islamicfoundation.ie/api/settings/"},
]


def _pick_path():
    """Prefer the installed system config, then a per-user one.

    Ordering matters: `neo-display` runs as root and therefore reads
    /etc/prayer-times-neo/config.json, so a plain user's `neo-ctl` must not
    silently create a second config under $HOME and edit that instead.
    """
    env = os.environ.get("NEO_CONFIG")
    if env:
        return env
    if os.path.exists(ETC_PATH):
        return ETC_PATH
    if os.path.exists(USER_PATH):
        return USER_PATH
    for candidate in (ETC_PATH, USER_PATH):
        folder = os.path.dirname(candidate)
        try:
            os.makedirs(folder, exist_ok=True)
            probe = os.path.join(folder, ".write-test")
            with open(probe, "w") as fh:
                fh.write("x")
            os.unlink(probe)
            return candidate
        except OSError:
            continue
    raise SystemExit("no writable config directory; set NEO_CONFIG")


def _list_of_pairs(raw, default):
    if not isinstance(raw, list) or len(raw) != 6:
        return [list(pair) for pair in default]
    out = []
    for entry in raw:
        if isinstance(entry, list) and len(entry) == 2:
            out.append([int(entry[0]), int(entry[1])])
        else:
            return [list(pair) for pair in default]
    return out


def settings_from_api(payload):
    """`PrayerSettings.fromJson`, accepting camelCase and the legacy lowercase keys."""
    if isinstance(payload, dict) and payload.get("settings") is not None:
        payload = payload["settings"]
    if not isinstance(payload, dict):
        raise ValueError("settings payload is not an object")

    def pick(*names, default=None):
        for name in names:
            if name in payload and payload[name] is not None:
                return payload[name]
        return default

    out = dict(DEFAULT_SETTINGS)
    out["hijriOffset"] = int(pick("hijriOffset", "hijrioffset", default=0))
    out["noJamaah"] = bool(pick("noJamaah", default=False))
    out["jummuahTime"] = [int(x) for x in pick("jummuahTime", "jummuahtime", default=[13, 15])]
    out["jummuahTime2"] = [int(x) for x in pick("jummuahTime2", "jummuahtime2", default=[14, 0])]
    out["jummuahMinutes"] = int(pick("jummuahMinutes", default=45))
    out["taraweehTime"] = [int(x) for x in pick("taraweehTime", "taraweehtime", default=[22, 0])]
    out["jamaahPerPrayer"] = [bool(x) for x in pick(
        "jamaahPerPrayer", default=[True, False, True, True, True, True])]
    out["jamaahMethods"] = list(pick(
        "jamaahMethods", "jamaahmethods",
        default=["afterthis", "", "afterthis", "afterthis", "afterthis", "afterthis"]))
    offsets = pick("jamaahOffsets", "jamaahoffsets")
    if offsets:
        offsets = list(offsets)
        offsets[1] = [0, 0]
        out["jamaahOffsets"] = _list_of_pairs(offsets, DEFAULT_SETTINGS["jamaahOffsets"])
    join = pick("joinMaghrib")
    if join is None:
        legacy = pick("join")
        join = (str(legacy) != "0") if legacy is not None else False
    out["joinMaghrib"] = bool(join)
    out["joinDhuhr"] = bool(pick("joinDhuhr", default=False))
    out["jummuah1Enabled"] = bool(pick("jummuah1Enabled", default=False))
    out["jummuah2Enabled"] = bool(pick("jummuah2Enabled", default=False))
    out["fetchedTime"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    return out


class Config:
    def __init__(self, path=None):
        self.path = path or os.environ.get("NEO_CONFIG") or _pick_path()
        self._lock = threading.Lock()
        self.data = {"prefs": dict(DEFAULT_PREFS), "settings": dict(DEFAULT_SETTINGS)}
        self.mtime = 0.0
        self.load(initial=True)

    # ------------------------------------------------------------------ files

    def load(self, initial=False):
        try:
            with open(self.path, encoding="utf-8") as fh:
                payload = json.load(fh)
        except FileNotFoundError:
            if initial:
                self.save()
            return False
        except (OSError, ValueError):
            return False

        prefs = dict(DEFAULT_PREFS)
        prefs.update(payload.get("prefs") or {})
        settings = dict(DEFAULT_SETTINGS)
        settings.update(payload.get("settings") or {})
        settings["jamaahOffsets"] = _list_of_pairs(
            settings.get("jamaahOffsets"), DEFAULT_SETTINGS["jamaahOffsets"])
        settings["jamaahPerPrayer"] = [bool(x) for x in settings.get("jamaahPerPrayer") or
                                       DEFAULT_SETTINGS["jamaahPerPrayer"]]
        settings["jamaahMethods"] = list(settings.get("jamaahMethods") or
                                         DEFAULT_SETTINGS["jamaahMethods"])
        with self._lock:
            self.data = {"prefs": prefs, "settings": settings}
            try:
                self.mtime = os.path.getmtime(self.path)
            except OSError:
                self.mtime = 0.0
        return True

    def reload_if_changed(self):
        try:
            mtime = os.path.getmtime(self.path)
        except OSError:
            return False
        if mtime <= self.mtime:
            return False
        return self.load()

    def save(self):
        with self._lock:
            payload = json.dumps(self.data, indent=2, sort_keys=False)
        folder = os.path.dirname(self.path)
        os.makedirs(folder, exist_ok=True)
        try:
            handle, temp = tempfile.mkstemp(dir=folder, prefix=".config-", suffix=".json")
        except PermissionError:
            raise SystemExit(
                "%s is not writable by %s; run with sudo (or set NEO_CONFIG)"
                % (self.path, os.environ.get("USER", "this user")))
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as fh:
                fh.write(payload)
                fh.write("\n")
            os.replace(temp, self.path)
        finally:
            if os.path.exists(temp):
                os.unlink(temp)
        try:
            self.mtime = os.path.getmtime(self.path)
        except OSError:
            pass

    # --------------------------------------------------------------- accessors

    @property
    def prefs(self):
        return self.data["prefs"]

    @property
    def settings(self):
        return self.data["settings"]

    def get(self, key, default=None):
        if key in DEFAULT_PREFS:
            return self.prefs.get(key, default)
        return self.settings.get(key, default)

    def set(self, **values):
        """Set keys in whichever section owns them, then persist once."""
        for key, value in values.items():
            if key in DEFAULT_PREFS:
                self.prefs[key] = value
            elif key in DEFAULT_SETTINGS:
                self.settings[key] = value
            else:
                raise KeyError("unknown config key: %s" % key)
        self.save()

    def signature(self):
        """Changes when anything that affects the frame changes."""
        import hashlib
        payload = json.dumps(self.data, sort_keys=True).encode("utf-8")
        return hashlib.sha1(payload).hexdigest()

    # ------------------------------------------------------------- online sync

    def sync(self, forced=False, timeout=25):
        """Fetch settings from `prefs.url`; same 59-minute guard as the app."""
        if not self.prefs.get("online"):
            return "online mode is off"
        last = self.settings.get("fetchedTime") or "2024-01-01T00:00:00"
        try:
            fetched = time.mktime(time.strptime(last, "%Y-%m-%dT%H:%M:%S"))
        except ValueError:
            fetched = 0
        if not forced and time.time() - fetched < 59 * 60:
            return "too soon (last fetch %s)" % last

        url = self.prefs.get("url") or "http://127.0.0.1/"
        request = urllib.request.Request(url, headers={"User-Agent": "prayer-times-neo/1.0"})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
            self.data["settings"] = settings_from_api(payload)
            self.save()
            return "fetched %s" % url
        except Exception as exc:                     # offline: keep the cache
            return "fetch failed: %s" % exc

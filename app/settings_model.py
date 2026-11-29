"""The settings themselves, independent of how they are shown.

`musalla-admin` (curses over SSH), the on-panel settings screen (`settings_panel.py`)
and the LAN form (`web_admin.py`) all edit the same fields. This module is the
one place that knows what those fields are and how a change is applied, so the
three surfaces cannot drift apart.

A `Field` reads through to the live `Config`, so a value changed over SSH shows
on the panel at the next frame without copying anything.

    model = SettingsModel(cfg)
    model.sections[0][1][0]        # Field('Online settings', 'bool', ...)
    model.change_field(field, +1)  # cycle / toggle / bump
    model.activate_field(field)    # 'text' tells the caller to open an editor
"""
import os
import shutil
from datetime import datetime

import subprocess

import version
import wifi
from config import PRESETS
from engine import CITY_IDS, CITY_NAMES, Schedule
from strings import STRINGS
from themes import THEMES

HERE = os.path.dirname(os.path.abspath(__file__))

PRAYERS = ["Fajr", "Sunrise", "Dhuhr", "Asr", "Maghrib", "Isha"]

TABS = ["Prayer & Screen", "City", "Theme & Branding", "Locale & System",
        "Wi-Fi"]

WIFI_ROWS = 8          # strongest networks listed on the screen


class Field:
    """One row: label plus the value, and how to change it.

    `kind` is bool | choice | number | text | action. `panel=False` marks a row
    that only makes sense in a terminal (fetching over the network, dumping a
    PNG, printing a path) so the on-panel screen can leave it out.
    """

    def __init__(self, label, kind, get, set_, values=None, hint="", panel=True,
                 net=None):
        self.label = label
        self.kind = kind
        self.get = get
        self.set = set_
        self.values = values or []
        self.hint = hint
        self.panel = panel
        self.net = net          # wifi.Network, for kind == "wifi"


class SettingsModel:
    def __init__(self, cfg):
        self.cfg = cfg
        self.status = ""
        self.tab = 0
        self.index = 0
        self.build()

    # ------------------------------------------------------------------ fields

    def build(self):
        cfg = self.cfg
        prefs, settings = cfg.prefs, cfg.settings

        def p(key):
            return lambda: prefs.get(key)

        def setp(key):
            def apply(value):
                cfg.set(**{key: value})
            return apply

        def s(key):
            return lambda: settings.get(key)

        def sets(key):
            def apply(value):
                cfg.set(**{key: value})
            return apply

        # 0 — prayer & screen
        prayer_fields = [
            Field("Online settings", "bool", p("online"), setp("online")),
            Field("Server URL", "text", p("url"), setp("url")),
            Field("Preset", "choice", self.preset_name, self.apply_preset,
                  [preset["name"] for preset in PRESETS]),
            Field("Fetch now", "action", lambda: "", self.fetch_now, panel=False),
        ]
        for index, label in enumerate(PRAYERS):
            if index == 1:
                continue
            prayer_fields.append(Field(
                "%-8s jamaah" % label, "bool",
                (lambda i=index: bool(settings["jamaahPerPrayer"][i])),
                (lambda value, i=index: self.set_jamaah(i, on=value))))
            prayer_fields.append(Field(
                "%-8s method" % label, "choice",
                (lambda i=index: settings["jamaahMethods"][i] or "afterthis"),
                (lambda value, i=index: self.set_jamaah(i, method=value)),
                ["afterthis", "fixed"]))
            prayer_fields.append(Field(
                "%-8s hours" % label, "number",
                (lambda i=index: settings["jamaahOffsets"][i][0]),
                (lambda value, i=index: self.set_jamaah(i, hours=value)), None, "0-23"))
            prayer_fields.append(Field(
                "%-8s mins" % label, "number",
                (lambda i=index: settings["jamaahOffsets"][i][1]),
                (lambda value, i=index: self.set_jamaah(i, minutes=value)), None, "0-59"))

        prayer_fields += [
            Field("Join Dhuhr + Asr", "bool", s("joinDhuhr"), sets("joinDhuhr")),
            Field("Join Maghrib + Isha", "bool", s("joinMaghrib"), sets("joinMaghrib")),
            Field("Hijri offset (days)", "number", s("hijriOffset"), self.set_hijri,
                  None, "-2..+2"),
            Field("Jumu'ah 1", "bool", s("jummuah1Enabled"), sets("jummuah1Enabled")),
            Field("Jumu'ah 1 time", "text", lambda: self.hhmm(settings["jummuahTime"]),
                  lambda value: self.set_time("jummuahTime", value), None, "HH:MM"),
            Field("Jumu'ah 2", "bool", s("jummuah2Enabled"), sets("jummuah2Enabled")),
            Field("Jumu'ah 2 time", "text", lambda: self.hhmm(settings["jummuahTime2"]),
                  lambda value: self.set_time("jummuahTime2", value), None, "HH:MM"),
            Field("Jumu'ah length (mins)", "number", s("jummuahMinutes"),
                  sets("jummuahMinutes"), None, "5-120"),
            Field("Layout", "choice", p("orientation"), setp("orientation"),
                  ["portrait", "landscape", "auto"]),
            Field("Panel rotation", "choice", p("rotation"), setp("rotation"),
                  [0, 90, 180, 270]),
            Field("Turn-off-mobile screen", "bool", p("showMobileMessage"),
                  setp("showMobileMessage")),
            Field("60-second countdown", "bool", p("prePrayerCountdown"),
                  setp("prePrayerCountdown")),
            Field("Extra overlay languages", "bool", p("extraOverlayLanguages"),
                  setp("extraOverlayLanguages")),
            Field("Power save", "bool", p("powerSave"), setp("powerSave")),
            Field("Power save after Isha", "number", p("powerSaveAfterIsha"),
                  setp("powerSaveAfterIsha"), None, "mins"),
            Field("Power save before Fajr", "number", p("powerSaveBeforeFajr"),
                  setp("powerSaveBeforeFajr"), None, "mins"),
            Field("Web admin", "bool", p("webAdmin"), setp("webAdmin")),
            Field("Web admin port", "number", p("webPort"), setp("webPort"), None, "1024+"),
        ]

        city_fields = [Field(CITY_NAMES.get(city, city), "action",
                             (lambda c=city: "selected" if prefs.get("city") == c else ""),
                             (lambda _value, c=city: self.set_city(c)))
                       for city in CITY_IDS]

        theme_fields = [Field("Theme: %s" % t.name, "action",
                              (lambda i=i: "selected"
                               if int(prefs.get("theme", 0)) == i else ""),
                              (lambda _value, i=i: self.set_theme(i)))
                        for i, t in enumerate(THEMES.themes)]
        theme_fields += [
            Field("Organisation name", "text", p("orgName"), setp("orgName")),
            Field("Logo", "action",
                  lambda: "replace ~/.config/musalla/logo.png",
                  self.show_logo, panel=False),
        ]

        system_fields = [
            Field("Language", "choice", p("locale"), setp("locale"),
                  ["english", "arabic", "bosnian"]),
            Field("Config file", "action", lambda: cfg.path, lambda _v: None,
                  panel=False),
            Field("Status", "action", lambda: self.status_line(), self.refresh_status,
                  panel=False),
            Field("Save a PNG of the screen", "action", lambda: "", self.dump_png,
                  panel=False),
            # Shown on the panel too: the first thing to quote in a bug report.
            Field("Version", "action", version.describe, lambda _v: None),
            Field("Check for updates", "action", lambda: "", self.check_updates,
                  panel=False),
        ]

        self.sections = list(zip(
            TABS, [prayer_fields, city_fields, theme_fields, system_fields,
                   self.wifi_fields()]))

    # ------------------------------------------------------------------- wi-fi

    def wifi_fields(self):
        """The networks the radio can hear, strongest first.

        Built from `wifi.networks()` (a cached scan), so a UI can rebuild this
        cheaply; scanning and connecting happen off the render thread.
        """
        if not wifi.available() or not wifi.has_radio():
            return [Field("Networks", "action", wifi.unavailable_reason,
                          lambda _value: None)]
        fields = [
            Field("Connection", "action", wifi.status, lambda _value: None),
            Field("Scan for networks", "action", lambda: "", self.scan_wifi),
        ]
        # `scan()` already sorts; a cache filled by hand (tests, demos) may not.
        found = sorted(wifi.networks(), key=lambda n: (not n.in_use, -n.signal))
        for net in found[:WIFI_ROWS]:
            fields.append(Field(
                net.ssid, "wifi",
                (lambda n=net: n.value_text()),
                (lambda password, n=net: self.join_wifi(n, password)),
                net=net))
        if not found:
            fields.append(Field("Networks", "action",
                                lambda: wifi.last_error() or "none found yet",
                                lambda _value: None))
        return fields

    def scan_wifi(self):
        found = wifi.scan()
        self.status = ("%d networks" % len(found) if found
                       else (wifi.last_error() or "no networks found"))
        self.build()
        return self.status

    def join_wifi(self, net, password=None):
        self.status = wifi.connect(net.ssid, password)
        self.build()
        return self.status

    def refresh_wifi(self, version):
        """Rebuild when a scan landed elsewhere. Returns True if it did."""
        if version == wifi.version():
            return False
        self.build()
        return True

    # ----------------------------------------------------------------- actions

    def set_jamaah(self, index, on=None, method=None, hours=None, minutes=None):
        per = list(self.cfg.settings["jamaahPerPrayer"])
        methods = list(self.cfg.settings["jamaahMethods"])
        offsets = [list(pair) for pair in self.cfg.settings["jamaahOffsets"]]
        if on is not None:
            per[index] = bool(on) and index != 1
        if method is not None:
            methods[index] = "" if index == 1 else method
        if hours is not None:
            offsets[index][0] = max(0, min(23, int(hours)))
        if minutes is not None:
            offsets[index][1] = max(0, min(59, int(minutes)))
        self.cfg.set(jamaahPerPrayer=per, jamaahMethods=methods, jamaahOffsets=offsets)

    def set_hijri(self, value):
        self.cfg.set(hijriOffset=max(-2, min(2, int(value))))

    def set_time(self, key, value):
        try:
            hour, minute = str(value).split(":")
            self.cfg.set(**{key: [max(0, min(23, int(hour))),
                                  max(0, min(59, int(minute)))]})
        except (ValueError, AttributeError):
            self.status = "time must be HH:MM"

    def set_city(self, city):
        self.cfg.set(city=city)

    def set_theme(self, index):
        self.cfg.set(theme=index)

    def preset_name(self):
        """Which preset the current URL is, so the row says something."""
        url = self.cfg.prefs.get("url")
        for preset in PRESETS:
            if preset["url"] == url:
                return preset["name"]
        return "custom"

    def apply_preset(self, name):
        match = [preset for preset in PRESETS if preset["name"] == name]
        if match:
            self.cfg.set(url=match[0]["url"])
            self.status = "url = %s" % match[0]["url"]

    def fetch_now(self):
        self.status = self.cfg.sync(forced=True)

    def show_logo(self):
        self.status = ("logo is read from %s on the display host"
                       % os.environ.get("MUSALLA_LOGO",
                                        "/var/lib/musalla/logo.png"))

    def status_line(self):
        now = datetime.now()
        schedule = Schedule(now, self.cfg.settings, self.cfg.prefs.get("city", "dublin"),
                            self.cfg.prefs.get("locale", "english"), STRINGS,
                            self.cfg.prefs)
        return "%s · next %s · %s" % (now.strftime("%H:%M"),
                                      schedule.next_prayer, schedule.city_name)

    def refresh_status(self):
        self.status = self.status_line()

    def check_updates(self):
        """Ask the update helper whether anything newer is upstream."""
        for command in ("musalla-update", os.path.join(HERE, os.pardir, "tools",
                                                       "musalla-update.sh")):
            path = shutil.which(command) or command
            if not os.path.exists(path):
                continue
            try:
                done = subprocess.run([path, "--check"], capture_output=True,
                                      text=True, timeout=60)
            except (OSError, subprocess.SubprocessError) as exc:
                self.status = "update check failed: %s" % exc
                return
            lines = [line for line in (done.stdout or "").splitlines() if line.strip()]
            self.status = lines[-1] if lines else (done.stderr or "no answer").strip()
            return
        self.status = "musalla-update is not installed"

    def dump_png(self):
        import kiosk
        layout, size = kiosk.layout_for(self.cfg)
        _, state, image = kiosk.frame(self.cfg, kiosk.now_dublin(),
                                            size, layout)
        path = "/tmp/musalla-screen.png"
        image.convert("RGB").save(path)
        self.status = "wrote %s (%s)" % (path, state)

    @staticmethod
    def hhmm(pair):
        try:
            return "%02d:%02d" % (int(pair[0]), int(pair[1]))
        except (TypeError, IndexError, ValueError):
            return "13:15"

    # -------------------------------------------------------------------- flow

    def fields(self):
        return self.sections[self.tab][1]

    def current(self):
        return self.fields()[self.index]

    def clamp(self):
        self.index = max(0, min(len(self.fields()) - 1, self.index))

    def change(self, delta):
        self.change_field(self.current(), delta)

    def change_field(self, field, delta):
        if field.kind == "bool":
            field.set(not field.get())
        elif field.kind == "choice":
            values = field.values
            current = field.get()
            try:
                position = values.index(current)
            except ValueError:
                position = 0
            field.set(values[(position + delta) % len(values)])
        elif field.kind == "number":
            field.set(int(field.get()) + delta)
        elif field.kind == "action" and field.set:
            field.set(None)

    def activate(self):
        return self.activate_field(self.current())

    def activate_field(self, field):
        """Toggle or apply a field. Returns 'text' when a caller must edit it."""
        if field.kind == "bool":
            field.set(not field.get())
        elif field.kind == "text":
            return "text"
        elif field.kind == "action":
            field.set(None)
        return ""

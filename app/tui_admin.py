#!/usr/bin/env python3
"""neo-admin — the settings screen over SSH, with no X and no browser.

Four tabs, laid out like the Flutter app: Prayer & Screen, City, Theme &
Branding, Locale & System. Changes are written immediately to config.json, so
the display picks them up within a second.

  ↓ ↑        move between fields
  ← →        change a choice / toggle / number
  Enter      toggle a yes/no, or edit a text field
  1 2 3 4    jump to a tab, Tab next tab
  s          show the config path, q quit
"""
import curses
import os
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from config import PRESETS, Config  # noqa: E402
from engine import CITY_IDS, CITY_NAMES, Schedule  # noqa: E402
from strings import STRINGS  # noqa: E402
from themes import THEMES  # noqa: E402

PRAYERS = ["Fajr", "Sunrise", "Dhuhr", "Asr", "Maghrib", "Isha"]

TABS = ["Prayer & Screen", "City", "Theme & Branding", "Locale & System"]


class Field:
    def __init__(self, label, kind, get, set_, values=None, hint=""):
        self.label = label
        self.kind = kind            # bool | choice | number | text | action
        self.get = get
        self.set = set_
        self.values = values or []
        self.hint = hint


class Admin:
    def __init__(self, cfg):
        self.cfg = cfg
        self.tab = 0
        self.index = 0
        self.status = ""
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
            Field("Preset", "choice", lambda: "-", self.apply_preset,
                  [preset["name"] for preset in PRESETS]),
            Field("Fetch now", "action", lambda: "", self.fetch_now),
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
                              (lambda i=i: "selected" if int(prefs.get("theme", 0)) == i else ""),
                              (lambda _value, i=i: self.set_theme(i)))
                        for i, t in enumerate(THEMES.themes)]
        theme_fields += [
            Field("Organisation name", "text", p("orgName"), setp("orgName")),
            Field("Logo", "action", lambda: "replace ~/.config/prayer-times-neo/logo.png",
                  self.show_logo),
        ]

        system_fields = [
            Field("Language", "choice", p("locale"), setp("locale"),
                  ["english", "arabic", "bosnian"]),
            Field("Config file", "action", lambda: cfg.path, lambda _v: None),
            Field("Status", "action", lambda: self.status_line(), self.refresh_status),
            Field("Save a PNG of the screen", "action", lambda: "", self.dump_png),
        ]

        self.tabs = [prayer_fields, city_fields, theme_fields, system_fields]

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

    def apply_preset(self, name):
        match = [p for p in PRESETS if p["name"] == name]
        if match:
            self.cfg.set(url=match[0]["url"])
            self.status = "url = %s" % match[0]["url"]

    def fetch_now(self):
        self.status = self.cfg.sync(forced=True)

    def show_logo(self):
        self.status = ("logo is read from %s on the display host"
                       % os.environ.get("NEO_LOGO", "/var/lib/prayer-times-neo/logo.png"))

    def status_line(self):
        now = datetime.now()
        schedule = Schedule(now, self.cfg.settings, self.cfg.prefs.get("city", "dublin"),
                            self.cfg.prefs.get("locale", "english"), STRINGS, self.cfg.prefs)
        return "%s · next %s · %s" % (now.strftime("%H:%M"),
                                      schedule.next_prayer, schedule.city_name)

    def refresh_status(self):
        self.status = self.status_line()

    def dump_png(self):
        import neo_display
        layout, size = neo_display.layout_for(self.cfg)
        _, state, image = neo_display.frame(self.cfg, neo_display.now_dublin(), size, layout)
        path = "/tmp/neo-screen.png"
        image.convert("RGB").save(path)
        self.status = "wrote %s (%s)" % (path, state)

    # -------------------------------------------------------------------- flow

    def fields(self):
        return self.tabs[self.tab]

    def clamp(self):
        self.index = max(0, min(len(self.fields()) - 1, self.index))

    def change(self, delta):
        field = self.fields()[self.index]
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
        field = self.fields()[self.index]
        if field.kind == "bool":
            field.set(not field.get())
        elif field.kind == "text":
            self.edit_text(field)
        elif field.kind == "action":
            field.set(None)

    def edit_text(self, field):
        height, width = self.screen.getmaxyx()
        value = str(field.get() or "")
        curses.echo()
        curses.curs_set(1)
        self.screen.move(height - 2, 0)
        self.screen.clrtoeol()
        self.screen.addstr(height - 2, 0, "> " + value)
        self.screen.refresh()
        self.screen.timeout(-1)
        try:
            typed = self.screen.getstr(height - 2, 2, 120).decode("utf-8", "replace")
        finally:
            curses.noecho()
            curses.curs_set(0)
            self.screen.timeout(250)
        if typed:
            field.set(typed.strip())
            self.status = "saved"

    # ------------------------------------------------------------------- paint

    def draw(self):
        self.screen.erase()
        height, width = self.screen.getmaxyx()
        title = " Prayer Times Ireland — neo admin "
        self.screen.attron(curses.A_REVERSE)
        self.screen.addstr(0, 0, title.ljust(width)[:width])
        self.screen.attroff(curses.A_REVERSE)

        x = 1
        for tab_index, name in enumerate(TABS):
            label = " %d %s " % (tab_index + 1, name)
            if tab_index == self.tab:
                self.screen.attron(curses.A_BOLD | curses.A_UNDERLINE)
            self.screen.addstr(1, x, label[:max(0, width - x - 1)])
            if tab_index == self.tab:
                self.screen.attroff(curses.A_BOLD | curses.A_UNDERLINE)
            x += len(label) + 1

        row = 3
        visible = height - 6
        fields = self.fields()
        offset = max(0, self.index - visible + 1)
        for position in range(offset, min(len(fields), offset + visible)):
            field = fields[position]
            selected = position == self.index
            label = field.label[:28]
            if field.kind == "bool":
                value = "yes" if field.get() else "no"
            elif field.kind == "action":
                value = str(field.get() or "")
            else:
                value = str(field.get())
                if field.hint:
                    value += "   (%s)" % field.hint
            line = "  %-28s %s" % (label, value)
            if selected:
                self.screen.attron(curses.A_REVERSE)
            self.screen.addstr(row, 1, line[:max(0, width - 2)])
            if selected:
                self.screen.attroff(curses.A_REVERSE)
            row += 1

        self.screen.addstr(height - 1, 1,
                          ("↑↓ move  ←→ change  Enter edit  [1-4] tab  q quit   %s"
                           % self.status)[:max(0, width - 2)])
        self.screen.refresh()

    def run(self, screen):
        self.screen = screen
        curses.curs_set(0)
        screen.timeout(250)
        while True:
            self.clamp()
            self.draw()
            key = screen.getch()
            if key in (ord("q"), 27):
                return 0
            if key in (curses.KEY_UP, ord("k")):
                self.index -= 1
            elif key in (curses.KEY_DOWN, ord("j")):
                self.index += 1
            elif key in (curses.KEY_LEFT, ord("h")):
                self.change(-1)
            elif key in (curses.KEY_RIGHT, ord("l")):
                self.change(1)
            elif key in (10, 13, curses.KEY_ENTER, ord(" ")):
                self.activate()
            elif key == 9:
                self.tab = (self.tab + 1) % len(TABS)
                self.index = 0
            elif ord("1") <= key <= ord("4"):
                self.tab = key - ord("1")
                self.index = 0
            elif key == ord("s"):
                self.status = "config %s" % self.cfg.path


def main():
    cfg = Config(sys.argv[1] if len(sys.argv) > 1 else None)
    admin = Admin(cfg)
    curses.wrapper(admin.run)
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""neo-admin — the settings screen over SSH, with no X and no browser.

Four tabs, laid out like the Flutter app: Prayer & Screen, City, Theme &
Branding, Locale & System. Changes are written immediately to config.json, so
the display picks them up within a second.

The same fields are drawn on the panel itself (Space on a keyboard attached to
the Pi, see `settings_panel.py`); both read `settings_model.py`.

  ↓ ↑        move between fields
  ← →        change a choice / toggle / number
  Enter      toggle a yes/no, or edit a text field
  1 2 3 4 5  jump to a tab, Tab next tab
  s          show the config path, q quit
"""
import curses
import sys

import wifi
from settings_model import SettingsModel, TABS


class Admin:
    def __init__(self, cfg, model=None):
        self.cfg = cfg
        self.model = model or SettingsModel(cfg)
        self.screen = None

    # The curses loop reads these the same way it always did.
    @property
    def tab(self):
        return self.model.tab

    @tab.setter
    def tab(self, value):
        self.model.tab = value

    @property
    def index(self):
        return self.model.index

    @index.setter
    def index(self, value):
        self.model.index = value

    @property
    def status(self):
        return self.model.status

    @status.setter
    def status(self, value):
        self.model.status = value

    # -------------------------------------------------------------------- flow

    def fields(self):
        return self.model.fields()

    def clamp(self):
        self.model.clamp()

    def change(self, delta):
        self.model.change(delta)

    def activate(self):
        field = self.model.current()
        if field.kind == "wifi":
            if field.net is not None and field.net.secured:
                self.edit_text(field, secret=True)
            else:
                self.status = self.model.join_wifi(field.net)
            return
        if field.kind == "text":
            self.edit_text(field)
        else:
            self.model.activate_field(field)

    def edit_text(self, field, secret=False):
        height, width = self.screen.getmaxyx()
        value = "" if secret else str(field.get() or "")
        if not secret:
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
            if field.kind == "wifi":
                self.status = self.model.join_wifi(field.net, typed.strip())
            else:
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
                          ("↑↓ move  ←→ change  Enter edit  [1-5] tab  q quit   %s"
                           % self.status)[:max(0, width - 2)])
        self.screen.refresh()

    def run(self, screen):
        self.screen = screen
        curses.curs_set(0)
        screen.timeout(250)
        # Scan once in the background; the Wi-Fi tab fills in when it lands.
        self.scan_job = wifi.Job(wifi.scan) if wifi.available() else None
        while True:
            if self.scan_job is not None and self.scan_job.done:
                found = self.scan_job.result or []
                self.scan_job = None
                self.model.build()
                self.status = ("%d networks" % len(found) if found
                               else (wifi.last_error() or "no networks found"))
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
            elif ord("1") <= key <= str(len(TABS)):
                self.tab = key - ord("1")
                self.index = 0
            elif key == ord("s"):
                self.status = "config %s" % self.cfg.path


def main():
    from config import Config

    cfg = Config(sys.argv[1] if len(sys.argv) > 1 else None)
    admin = Admin(cfg)
    curses.wrapper(admin.run)
    return 0


if __name__ == "__main__":
    sys.exit(main())

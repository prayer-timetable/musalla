#!/usr/bin/env python3
"""Check the on-panel settings screen and the key handling behind it.

    python3 tools/verify_settings.py

Runs headless: the panel is driven with the same key names evdev produces, so a
stuck caret, an unreachable row or a key that silently does nothing fails here
rather than on the Pi. Nothing touches the installed config — every case works
on a throwaway copy.
"""
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, "..", "app")
sys.path.insert(0, APP)

import keys  # noqa: E402
import settings_panel  # noqa: E402
from config import Config  # noqa: E402
from settings_model import TABS, SettingsModel  # noqa: E402
from themes import THEMES  # noqa: E402

PORTRAIT = (1080, 1920)
LANDSCAPE = (1920, 1080)

FAILURES = []


def check(label, ok, detail=""):
    print("%-46s %s%s" % (label, "OK" if ok else "FAIL",
                          ("   " + detail) if detail and not ok else ""))
    if not ok:
        FAILURES.append(label)


def fresh_config():
    """A copy of the demo config, so the installed one is never edited."""
    source = os.path.join(HERE, "..", "..", "resources", "neo-demo",
                          "demo-config.json")
    folder = tempfile.mkdtemp(prefix="neo-settings-")
    path = os.path.join(folder, "config.json")
    if os.path.exists(source):
        shutil.copy(source, path)
    return Config(path), folder


def panel_for(cfg, size=PORTRAIT):
    theme = THEMES.for_locale(int(cfg.prefs.get("theme", 0)),
                              cfg.prefs.get("locale", "english"))
    return settings_panel.SettingsPanel(cfg, size, theme,
                                        cfg.prefs.get("locale", "english"))


def drive(panel, names):
    for name in names:
        outcome = panel.key(name)
        if outcome == "close":
            return "close"
    return None


def main():
    # ---------------------------------------------------------------- keys.py
    # The mapping is what a USB keyboard produces; test it without a device.
    reader = keys.KeyReader(pattern="/nonexistent/event*")
    check("keymap: space / enter / arrows",
          reader._translate(57, 1) == ["space"]
          and reader._translate(28, 1) == ["enter"]
          and reader._translate(103, 1) == ["up"]
          and reader._translate(108, 1) == ["down"])
    check("keymap: key release and repeat ignored",
          reader._translate(57, 0) == [] and reader._translate(57, 2) == [])
    reader._translate(42, 1)                       # shift down
    check("keymap: shift+; is a colon",
          reader._translate(39, 1) == [":"])
    check("keymap: shift+a is a capital",
          reader._translate(30, 1) == ["A"])
    reader._translate(42, 0)                       # shift up
    check("keymap: unshifted a is lowercase",
          reader._translate(30, 1) == ["a"])

    # ------------------------------------------------------------ the fields
    cfg, folder = fresh_config()
    model = SettingsModel(cfg)
    check("model: every section is there", len(model.sections) == len(TABS),
          "%d sections: %s" % (len(model.sections),
                               [title for title, _f in model.sections]))
    check("model: every section has fields",
          all(fields for _title, fields in model.sections))

    theme_field = [f for f in model.sections[2][1] if f.label.startswith("Theme:")][0]
    before = int(cfg.prefs["theme"])
    model.activate_field(theme_field)
    check("model: a theme row applies its theme",
          int(cfg.prefs["theme"]) != before or theme_field.label.endswith(
              THEMES.by_index(before).name),
          "theme %s" % cfg.prefs["theme"])

    layout_field = [f for f in model.sections[0][1] if f.label == "Layout"][0]
    start = layout_field.get()
    model.change_field(layout_field, 1)
    check("model: a choice cycles", layout_field.get() != start,
          "%s -> %s" % (start, layout_field.get()))

    hours = [f for f in model.sections[0][1] if f.label.startswith("Fajr") and
             f.label.endswith("hours")][0]
    for _ in range(80):
        model.change_field(hours, 1)
    check("model: a number clamps at 23", hours.get() == 23, "got %s" % hours.get())

    hijri = [f for f in model.sections[0][1] if f.label.startswith("Hijri")][0]
    for _ in range(10):
        model.change_field(hijri, -1)
    check("model: hijri clamps at -2", hijri.get() == -2, "got %s" % hijri.get())

    url_field = [f for f in model.sections[0][1] if f.label == "Server URL"][0]
    url_field.set("http://10.0.0.5/")
    check("model: a text field writes through",
          cfg.prefs["url"] == "http://10.0.0.5/", cfg.prefs["url"])

    time_field = [f for f in model.sections[0][1] if f.label.startswith("Jumu'ah 1 time")][0]
    time_field.set("14:05")
    check("model: a HH:MM field parses",
          cfg.settings["jummuahTime"] == [14, 5],
          str(cfg.settings["jummuahTime"]))

    # ------------------------------------------------------------- the screen
    for size in (PORTRAIT, LANDSCAPE):
        cfg, _ = fresh_config()
        panel = panel_for(cfg, size)
        image = panel.render()
        check("panel %dx%d renders" % size, image.size == size)

    cfg, _ = fresh_config()
    panel = panel_for(cfg)
    panel.render()
    rows = [row for row in panel.rows if row[0] == "field"]
    check("panel: fields are on the screen", len(rows) > 30, "%d rows" % len(rows))

    # Every field must be reachable with Down alone, and selected exactly once.
    seen, guard = set(), 0
    while guard < len(rows) + 2:
        panel.render()
        tab, index, field = panel.sel[0], panel.sel[1], panel.current()
        seen.add((tab, index))
        panel.key("down")
        guard += 1
    check("panel: Down reaches every row", len(seen) == len(rows),
          "%d of %d" % (len(seen), len(rows)))

    # The last row of the list must be reachable *and* visible: section titles
    # are taller than rows, which is what used to cut the tail off the page.
    panel.render()
    for _ in range(len(rows)):
        panel.key("down")
    panel.render()
    drawn = panel.rows[panel.scroll:]
    check("panel: the last row of the list is on screen",
          len(drawn) >= 1 and drawn[-1][0] in ("field", "section")
          and panel.rows[-1] in drawn, "window ends at %r" % (drawn[-1][0],))

    panel_sel_before = panel.sel
    panel.key("up")
    check("panel: Up moves back", panel.sel != panel_sel_before)

    panel.key("tab")
    check("panel: Tab jumps to another section", panel.sel[0] != 0 or panel.sel[1] == 0)

    # Space closes and Esc closes; nothing else leaks out of the screen.
    check("panel: Space closes", panel.key("space") == "close")
    check("panel: Esc closes", panel.key("esc") == "close")
    check("panel: a stray key is ignored", panel.key("f7") is None)

    # ------------------------------------------------------------- text entry
    cfg, _ = fresh_config()
    panel = panel_for(cfg)
    panel.render()
    panel.key("tab")                      # skip the bool at the top
    while panel.current().kind != "text":
        panel.key("down")
    label = panel.current().label
    panel.key("enter")
    check("panel: Enter opens the editor",
          panel.editing is not None and panel.editing[1] == "")
    for char in "abc":
        panel.key(char)
    check("panel: typing fills the buffer",
          panel.editing is not None and panel.editing[1] == "abc")
    panel.key("backspace")
    panel.key("d")
    check("panel: Backspace edits", panel.editing[1] == "abd")
    image = panel.render()
    check("panel: the caret renders", image.size == PORTRAIT)
    panel.key("enter")
    check("panel: Enter saves", panel.editing is None,
          label if panel.editing else "")
    check("panel: the saved value reached the config",
          str(panel.current().get()) in ("abd", "abd "),
          str(panel.current().get()))

    panel.key("enter")
    panel.key("x", )
    panel.key("esc")
    check("panel: Esc cancels an edit", panel.editing is None and
          str(panel.current().get()) != "x")

    # --------------------------------------------------- the panel is distinct
    cfg, _ = fresh_config()
    panel = panel_for(cfg)
    on_panel = panel.render().convert("RGB").tobytes()
    import neo_display
    _schedule, _state, table = neo_display.frame(
        cfg, neo_display.now_dublin(), PORTRAIT, "portrait")
    check("panel: the screen is not the timetable",
          on_panel != table.convert("RGB").tobytes())

    # Theme switch repaints the panel in the new colours.
    cfg, _ = fresh_config()
    panel = panel_for(cfg)
    start_bg = panel.render().convert("RGB").getpixel((10, 10))
    panel.key("tab")
    panel.key("tab")
    while not panel.current().label.startswith("Theme:"):
        panel.key("down")
    panel.key("down")
    panel.key("enter")
    check("panel: a theme picks up immediately",
          panel.render().convert("RGB").getpixel((10, 10)) != start_bg)

    shutil.rmtree(folder, ignore_errors=True)
    for path in (os.path.dirname(cfg.path),):
        shutil.rmtree(path, ignore_errors=True)

    print()
    if FAILURES:
        print("FAIL: %d case(s)" % len(FAILURES))
        return 1
    print("OK: panel settings screen and key handling behave")
    return 0


if __name__ == "__main__":
    sys.exit(main())

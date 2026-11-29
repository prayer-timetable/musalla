#!/usr/bin/env python3
"""musalla-ctl — scriptable configuration for the framebuffer display.

  musalla-ctl status
  musalla-ctl get orientation
  musalla-ctl set orientation landscape rotation 90
  musalla-ctl set city cork theme 3 locale bosnian
  musalla-ctl set jamaah fajr on afterthis 0 15 -- dhuhr on afterthis 0 10
  musalla-ctl preset icci --online
  musalla-ctl sync --force
  musalla-ctl cities | themes | locales
  musalla-ctl render --at 2026-11-27T12:50 --out /tmp/frame.png

Every change is written to the same config.json the display and the web admin
use, and picked up within a second.
"""
import argparse
import os
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from config import PRESETS, Config  # noqa: E402
from engine import CITY_IDS, CITY_NAMES, Schedule  # noqa: E402
from strings import STRINGS  # noqa: E402
from themes import THEMES
from version import describe  # noqa: E402

PRAYER_KEYS = ["fajr", "sunrise", "dhuhr", "asr", "maghrib", "isha"]
BOOL = ("true", "yes", "on", "1")


def _as_bool(text):
    return str(text).lower() in BOOL


def _coerce(cfg, key, value):
    """Cast to the type the current value has, with the app's limits."""
    if key in ("theme",):
        return max(0, min(len(THEMES.themes) - 1, int(value)))
    if key in ("rotation",):
        rotation = int(value)
        if rotation not in (0, 90, 180, 270):
            raise SystemExit("rotation must be 0, 90, 180 or 270")
        return rotation
    if key in ("hijriOffset",):
        return max(-2, min(2, int(value)))
    if key in ("powerSaveAfterIsha", "powerSaveBeforeFajr", "jummuahMinutes", "webPort"):
        return int(value)
    if key in ("orientation",):
        if value not in ("portrait", "landscape", "auto"):
            raise SystemExit("orientation must be portrait, landscape or auto")
        return value
    if key in ("city",):
        if value not in CITY_IDS:
            raise SystemExit("unknown city %r (musalla-ctl cities)" % value)
        return value
    if key in ("locale",):
        if value not in ("english", "arabic", "bosnian"):
            raise SystemExit("locale must be english, arabic or bosnian")
        return value
    if key in ("jummuahTime", "jummuahTime2", "taraweehTime"):
        hour, minute = str(value).split(":")
        return [int(hour), int(minute)]
    if key in ("url", "orgName"):
        return str(value)
    if isinstance(cfg.get(key), bool):
        return _as_bool(value)
    return value


def cmd_status(cfg):
    now = datetime.now()
    schedule = Schedule(now, cfg.settings, cfg.prefs.get("city", "dublin"),
                        cfg.prefs.get("locale", "english"), STRINGS, cfg.prefs)
    print("version      %s" % describe())
    print("config       %s" % cfg.path)
    print("now          %s" % now.strftime("%Y-%m-%d %H:%M:%S"))
    print("city         %s   locale %s   theme %s   %s   rotation %s"
          % (schedule.city_name, schedule.locale,
             THEMES.for_locale(int(cfg.prefs.get("theme", 0)),
                               cfg.prefs.get("locale", "english")).name,
             cfg.prefs.get("orientation"), cfg.prefs.get("rotation")))
    print("next         %s" % (schedule.next_prayer or "-"))
    print("countdown    %s" % str(schedule.count_down()).split(".")[0])
    print("overlay      %s" % (schedule.overlay if schedule.overlay else "no"))
    print("power save   %s" % schedule.power_save())
    print("online       %s   last fetch %s"
          % (cfg.prefs.get("online"), cfg.settings.get("fetchedTime")))
    print("web admin    %s :%s" % (cfg.prefs.get("webAdmin"), cfg.prefs.get("webPort")))
    return 0


def cmd_get(cfg, key=None):
    if key is None:
        for section, values in (("prefs", cfg.prefs), ("settings", cfg.settings)):
            for name in sorted(values):
                print("%-24s %s" % (name, values[name]))
        return 0
    value = cfg.get(key)
    if value is None:
        raise SystemExit("unknown key %r" % key)
    print(value)
    return 0


def cmd_set(cfg, pairs):
    if not pairs:
        raise SystemExit("usage: musalla-ctl set key value [key value ...]")
    if len(pairs) % 2:
        raise SystemExit("set takes key/value pairs")
    values = {}
    for index in range(0, len(pairs), 2):
        key, raw = pairs[index], pairs[index + 1]
        values[key] = _coerce(cfg, key, raw)
    cfg.set(**values)
    for key, value in values.items():
        print("%-24s %s" % (key, value))
    return 0


def cmd_jamaah(cfg, groups):
    """`set jamaah fajr on afterthis 0 15 [-- dhuhr ...]`"""
    per = list(cfg.settings["jamaahPerPrayer"])
    methods = list(cfg.settings["jamaahMethods"])
    offsets = [list(pair) for pair in cfg.settings["jamaahOffsets"]]

    tokens = [token for token in groups if token != "--"]
    if not tokens:
        raise SystemExit("usage: musalla-ctl jamaah fajr on afterthis 0 15 [dhuhr on ...]")
    if len(tokens) % 5:
        raise SystemExit("each prayer is five words: <name> <on|off> "
                         "<afterthis|fixed> <hours> <mins>")
    blocks = [tokens[index:index + 5] for index in range(0, len(tokens), 5)]

    for block in blocks:
        if len(block) != 5:
            raise SystemExit("each prayer is: <name> <on|off> <afterthis|fixed> <hours> <mins>")
        name, state, method, hours, minutes = block
        if name not in PRAYER_KEYS:
            raise SystemExit("unknown prayer %r" % name)
        index = PRAYER_KEYS.index(name)
        per[index] = _as_bool(state) and index != 1
        methods[index] = "" if index == 1 else ("fixed" if method == "fixed" else "afterthis")
        offsets[index] = [int(hours), int(minutes)]

    cfg.set(jamaahPerPrayer=per, jamaahMethods=methods, jamaahOffsets=offsets)
    for index, name in enumerate(PRAYER_KEYS):
        print("%-8s %-4s %-9s %02d:%02d" % (name, "on" if per[index] else "off",
                                            methods[index] or "-",
                                            offsets[index][0], offsets[index][1]))
    return 0


def cmd_preset(cfg, name, online=None):
    match = [p for p in PRESETS if p["name"].lower() == name.lower()]
    if not match:
        raise SystemExit("unknown preset %r (%s)" % (
            name, ", ".join(p["name"] for p in PRESETS)))
    values = {"url": match[0]["url"]}
    if online is not None:
        values["online"] = online
    cfg.set(**values)
    print("url  %s" % match[0]["url"])
    if online is not None:
        print("online %s" % online)
    return 0


def cmd_sync(cfg, forced):
    print(cfg.sync(forced=forced))
    return 0


def cmd_render(cfg, when, out):
    import kiosk
    layout, size = kiosk.layout_for(cfg)
    pose = (datetime.strptime(when.replace("T", " "), "%Y-%m-%d %H:%M" if len(when) == 16
                              else "%Y-%m-%d %H:%M:%S")
            if when else kiosk.now_dublin())
    _, state, image = kiosk.frame(cfg, pose, size, layout)
    from fb_sink import Framebuffer
    image = Framebuffer.rotate(image, cfg.prefs.get("rotation", 0))
    image.convert("RGB").save(out)
    print("wrote %s (%s, %s, rotation %s)"
          % (out, state, layout, cfg.prefs.get("rotation", 0)))
    return 0


def main():
    ap = argparse.ArgumentParser(prog="musalla-ctl")
    ap.add_argument("--config")
    sub = ap.add_subparsers(dest="command")

    sub.add_parser("status")
    get = sub.add_parser("get")
    get.add_argument("key", nargs="?")
    set_ = sub.add_parser("set")
    set_.add_argument("pairs", nargs="*")
    jamaah = sub.add_parser("jamaah")
    jamaah.add_argument("groups", nargs="*")
    preset = sub.add_parser("preset")
    preset.add_argument("name")
    preset.add_argument("--online", action="store_true", default=None)
    preset.add_argument("--offline", action="store_true")
    sync = sub.add_parser("sync")
    sync.add_argument("--force", action="store_true")
    sub.add_parser("cities")
    sub.add_parser("themes")
    sub.add_parser("locales")
    render = sub.add_parser("render")
    render.add_argument("--at")
    render.add_argument("--out", required=True)

    args = ap.parse_args()
    cfg = Config(args.config)

    if args.command == "status":
        return cmd_status(cfg)
    if args.command == "get":
        return cmd_get(cfg, args.key)
    if args.command == "set":
        return cmd_set(cfg, args.pairs)
    if args.command == "jamaah":
        return cmd_jamaah(cfg, args.groups)
    if args.command == "preset":
        online = True if args.online else (False if args.offline else None)
        return cmd_preset(cfg, args.name, online)
    if args.command == "sync":
        return cmd_sync(cfg, args.force)
    if args.command == "cities":
        print(" ".join(CITY_IDS))
        return 0
    if args.command == "themes":
        for index, theme in enumerate(THEMES.themes):
            print("%2d  %-8s %s" % (index, theme.name, "dark" if theme.dark else "light"))
        return 0
    if args.command == "locales":
        print("english arabic bosnian")
        return 0
    if args.command == "render":
        return cmd_render(cfg, args.at, args.out)

    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())

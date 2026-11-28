#!/usr/bin/env python3
"""Prayer Times Ireland — headless framebuffer display (no X, no browser).

  neo-display.py                      run forever (systemd)
  neo-display.py --once               render one frame and exit
  neo-display.py --render-at 2026-11-27T12:50 --out /tmp/frame.png
  neo-display.py --dump               print the day's timetable and next/prev
  neo-display.py --dry-run            loop, but report redraws instead of writing
  neo-display.py --settings --out x.png --keys down,right
                                      the on-panel settings screen (Space opens it)

The timetable logic lives in `engine.py` (a port of prayer_timetable's map mode
exactly as prayer-times-ireland calls it); the look lives in
`render_portrait.py` / `render_landscape.py`.
"""
import argparse
import os
import sys
import time
import traceback
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import render_landscape  # noqa: E402
import render_overlays  # noqa: E402
import render_portrait  # noqa: E402
import settings_panel  # noqa: E402
from config import Config  # noqa: E402
from engine import Schedule  # noqa: E402
from fb_sink import Framebuffer, sink_for  # noqa: E402
from strings import STRINGS  # noqa: E402
from themes import THEMES  # noqa: E402

CYCLE_SECONDS = 15
TICK_SECONDS = 1

PORTRAIT = (1080, 1920)
LANDSCAPE = (1920, 1080)


def now_dublin():
    """Wall-clock time in Europe/Dublin, naive (all rendering is wall clock)."""
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("Europe/Dublin")).replace(tzinfo=None)


def layout_for(cfg, orientation=None):
    choice = orientation or cfg.prefs.get("orientation", "portrait")
    if choice == "landscape":
        return "landscape", LANDSCAPE
    if choice == "portrait":
        return "portrait", PORTRAIT
    # auto: use the panel aspect ratio
    try:
        sink = Framebuffer()
        aspect = sink.width / float(sink.height) if sink.height else 0.5625
    except Exception:
        aspect = 0.5625
    return ("landscape", LANDSCAPE) if aspect > 1 else ("portrait", PORTRAIT)


def build_schedule(cfg, when):
    return Schedule(when, cfg.settings, cfg.prefs.get("city", "dublin"),
                    cfg.prefs.get("locale", "english"), STRINGS, cfg.prefs)


def theme_for(cfg):
    return THEMES.for_locale(int(cfg.prefs.get("theme", 0)),
                             cfg.prefs.get("locale", "english"))


def open_keys():
    """Keyboard for the panel's Space key, or None when there is none."""
    try:
        from keys import KeyReader
        reader = KeyReader()
        print("keyboard: %s" % (reader.describe() or "none attached"), flush=True)
        return reader
    except Exception as exc:            # no /dev/input, or no permission
        print("keyboard unavailable: %s" % exc, flush=True)
        return None


def frame(cfg, when, size, layout):
    schedule = build_schedule(cfg, when)
    theme = theme_for(cfg)

    if schedule.power_save(cfg.prefs):
        return schedule, "power", render_overlays.render_power_save(size, schedule)
    # The app only shows the dark in-progress screen when the setting is on
    # (`showPrayerDark = overlayOn && countdown == null && showMobileMessage`).
    if schedule.overlay is not None and cfg.prefs.get("showMobileMessage", True):
        return schedule, "in-progress", render_overlays.render_in_progress(
            size, schedule, theme, cfg.prefs, schedule.overlay)
    if schedule.countdown is not None:
        return schedule, "countdown", render_overlays.render_countdown(
            size, schedule, theme, cfg.prefs, schedule.countdown)

    renderer = render_landscape if layout == "landscape" else render_portrait
    return schedule, "timetable", renderer.render(schedule, theme, cfg.prefs)


def tick_strips(cfg, when, layout):
    """The parts that change every second: the countdown band and the clock.

    The header clock has seconds, so leaving it out of the tick leaves it
    showing the time of the last full repaint (a minute-old clock is worse than
    no seconds at all).
    """
    schedule = build_schedule(cfg, when)
    theme = theme_for(cfg)
    renderer = render_landscape if layout == "landscape" else render_portrait
    strips = [renderer.render_band(schedule, theme)]
    clock = getattr(renderer, "render_clock", None)
    if clock is not None:
        strips.append(clock(schedule, theme))
    return schedule, strips


def band_frame(cfg, when, layout):
    """Back-compat: just the countdown strip (tools/measure_1hz.py)."""
    schedule, strips = tick_strips(cfg, when, layout)
    return schedule, strips[0]


def redraw_key(schedule, state):
    prayer = schedule.next_prayer
    return (
        schedule.now.date().isoformat(),
        state,
        prayer.name if prayer else None,
        prayer.prayer_time.strftime("%H:%M") if prayer else None,
        prayer.jamaah_time.strftime("%H:%M") if prayer else None,
        schedule.countdown,
        schedule.is_tomorrow,
        int(schedule.countdown or 0) if state == "countdown" else None,
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true", help="render one frame and exit")
    ap.add_argument("--out", help="write a PNG instead of the framebuffer")
    ap.add_argument("--render-at", help="pose the clock, e.g. 2026-11-27T12:50")
    ap.add_argument("--dump", action="store_true", help="print the timetable only")
    ap.add_argument("--dry-run", action="store_true", help="never write the panel")
    ap.add_argument("--config", help="path to config.json")
    ap.add_argument("--orientation", choices=["portrait", "landscape", "auto"])
    ap.add_argument("--settings", action="store_true",
                    help="render the on-panel settings screen instead of the timetable")
    ap.add_argument("--keys", default="",
                    help="with --settings: comma-separated keys to apply first")
    ap.add_argument("--no-keys", action="store_true", help="ignore the keyboard")
    args = ap.parse_args()

    cfg = Config(args.config)

    if args.render_at:
        text = args.render_at.replace("T", " ")
        fmt = "%Y-%m-%d %H:%M" if len(text) == 16 else "%Y-%m-%d %H:%M:%S"
        when = datetime.strptime(text, fmt)
    else:
        when = now_dublin()

    layout, size = layout_for(cfg, args.orientation)

    if args.dump:
        schedule = build_schedule(cfg, when)
        terms = STRINGS.terms(schedule.locale)
        print("date        %s (%s)" % (when.date().isoformat(), when.strftime("%A")))
        print("city        %s   locale %s   orientation %s"
              % (schedule.city_name, schedule.locale, layout))
        for prayer in schedule.prayers:
            print("  %-10s adhan %s   iqamah %s%s"
                  % (prayer.name, prayer.prayer_time.strftime("%H:%M"),
                     prayer.jamaah_time.strftime("%H:%M") if prayer.is_jamaah_on else "-",
                     "  [next]" if prayer is schedule.next_prayer else ""))
        print("now         %s" % when.strftime("%Y-%m-%d %H:%M:%S"))
        print("next        %s" % (schedule.next_prayer or "-"))
        print("countdown   %s" % schedule.count_down())
        print("overlay     %s" % ("in progress: %s" % schedule.overlay
                                  if schedule.overlay else "no"))
        print("power save  %s" % schedule.power_save(cfg.prefs))
        return 0

    sink = sink_for(args.out) if (args.out or args.dry_run) else sink_for(None)

    if args.settings:
        panel = settings_panel.SettingsPanel(
            cfg, size, theme_for(cfg), cfg.prefs.get("locale", "english"))
        for name in [item.strip() for item in args.keys.split(",") if item.strip()]:
            panel.key(name)
        image = panel.render(when)
        if args.out:
            sink.write_full(image, cfg.prefs.get("rotation", 0))
            print("wrote %s (settings, %dx%d)" % (args.out, size[0], size[1]))
        elif args.dry_run:
            print("dry-run: settings screen (%dx%d)" % (size[0], size[1]))
        else:
            sink.write_full(image, cfg.prefs.get("rotation", 0))
            print("settings frame written", flush=True)
        return 0

    schedule, state, image = frame(cfg, when, size, layout)
    if args.out:
        sink.write_full(image, cfg.prefs.get("rotation", 0))
        print("wrote %s (%s, %dx%d)" % (args.out, state, size[0], size[1]))
        return 0
    if args.dry_run:
        print("dry-run: %s frame for %s (%dx%d)"
              % (state, when.strftime("%Y-%m-%d %H:%M:%S"), size[0], size[1]))
        if args.once:
            return 0
    else:
        sink.write_full(image, cfg.prefs.get("rotation", 0))
        print("frame written (%s, %s)" % (when.strftime("%H:%M:%S"), state), flush=True)
        if args.once:
            return 0

    if cfg.prefs.get("webAdmin", True):
        try:
            from web_admin import start_in_thread
            start_in_thread(cfg, port_for(cfg))
        except Exception as exc:
            print("web admin unavailable: %s" % exc, flush=True)

    last_key = None
    last_second = None
    last_layout = layout
    last_signature = cfg.signature()
    sync_due = time.time() + 15

    reader = None if args.no_keys else open_keys()
    panel = None            # the settings screen, when Space opened it
    panel_second = None

    while True:
        # Block on the keyboard instead of sleeping: a keypress can then be
        # seen on the next frame, and the tick still lands every second.
        pressed = reader.poll(TICK_SECONDS) if reader else (time.sleep(TICK_SECONDS) or [])
        try:
            cfg.reload_if_changed()
            when = now_dublin()

            # Space opens the settings screen from the timetable. The key is
            # consumed here, but anything else pressed in the same batch goes
            # to the screen below, so "space, down, down" works when typed fast.
            if panel is None and "space" in pressed:
                panel = settings_panel.SettingsPanel(
                    cfg, size, theme_for(cfg), cfg.prefs.get("locale", "english"))
                panel.start_scan()          # the Wi-Fi list fills in on its own
                panel_second = when.second
                print("settings open (space on the panel)", flush=True)
                if not args.dry_run:
                    sink.write_full(panel.render(when),
                                    cfg.prefs.get("rotation", 0))
                pressed = [name for name in pressed if name != "space"]

            if panel is not None:
                # The settings screen owns the panel while it is open: no
                # schedule ticking, no band writes.
                dirty = False
                for name in pressed:
                    outcome = panel.key(name)
                    if outcome == "close":
                        panel = None
                        last_key = None         # repaint the timetable in full
                        break
                    if outcome == "repaint":
                        dirty = True
                if panel is None:
                    print("settings closed", flush=True)
                    continue
                if not args.dry_run and (dirty or when.second != panel_second):
                    panel_second = when.second
                    sink.write_full(panel.render(when),
                                    cfg.prefs.get("rotation", 0))
                elif args.dry_run and dirty:
                    print("settings redraw (%d rows visible)"
                          % panel.visible, flush=True)
                continue

            if time.time() >= sync_due:
                sync_due = time.time() + 60 * 60
                result = cfg.sync()
                if cfg.prefs.get("online"):
                    print("online sync: %s" % result, flush=True)

            if cfg.signature() != last_signature:
                # Theme, city, names, language, jamaah, rotation: anything in
                # config.json can change the picture, so repaint unconditionally
                # rather than waiting for the schedule key to move.
                last_signature = cfg.signature()
                new_layout, new_size = layout_for(cfg)
                layout, size = new_layout, new_size
                last_key = None

            schedule, state, image = frame(cfg, when, size, layout)
            key = redraw_key(schedule, state)

            if key != last_key:
                if args.dry_run:
                    print("%s redraw -> %s | next=%s | %s"
                          % (when.strftime("%H:%M:%S"), state,
                             schedule.next_prayer, layout), flush=True)
                else:
                    sink.write_full(image, cfg.prefs.get("rotation", 0))
                last_key = key
                last_second = when.second
                continue

            if state == "timetable" and when.second != last_second and not args.dry_run:
                last_second = when.second
                _tick, strips = tick_strips(cfg, when, layout)
                for strip, placement in strips:
                    # Renderers return where the strip belongs; the sink wants
                    # a rect.
                    if len(placement) == 2:
                        band_x, band_y = placement
                        rect = (band_x, band_y,
                                band_x + strip.width, band_y + strip.height)
                    else:
                        rect = tuple(placement)
                    sink.write_band(strip, rect, cfg.prefs.get("rotation", 0),
                                    logical_size=size)
        except KeyboardInterrupt:
            return 0
        except Exception:
            traceback.print_exc()
            time.sleep(5)


def port_for(cfg):
    return int(cfg.prefs.get("webPort", 8080))


if __name__ == "__main__":
    sys.exit(main())

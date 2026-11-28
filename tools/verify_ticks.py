#!/usr/bin/env python3
"""Check that the per-second strips land exactly where the frame drew them.

    python3 tools/verify_ticks.py

The display repaints the countdown band and the clock every second instead of
redrawing an 8 MB frame. That is only correct if each strip is drawn at the same
coordinates as in the full frame — getting it wrong leaves the clock frozen, or
the band over the table. This renders the frame, then each strip, and compares
the strip pixel-for-pixel against the frame region it claims.
"""
import os
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))

import neo_display  # noqa: E402
import render_landscape  # noqa: E402
import render_portrait  # noqa: E402
from config import Config  # noqa: E402
from themes import THEMES  # noqa: E402

FAILURES = []


def check(label, ok, detail=""):
    print("%-52s %s%s" % (label, "OK" if ok else "FAIL",
                          ("   " + detail) if detail else ""))
    if not ok:
        FAILURES.append(label)


def compare(region, strip):
    if region.size != strip.size:
        return False, "size %s vs %s" % (region.size, strip.size)
    a = region.convert("RGB").tobytes()
    b = strip.convert("RGB").tobytes()
    if a == b:
        return True, ""
    differing = sum(1 for x, y in zip(a, b) if x != y)
    return False, "%d channel values differ" % differing


def main():
    demo = os.path.join(HERE, "..", "..", "resources", "neo-demo",
                        "demo-config.json")
    cfg = Config(demo if os.path.exists(demo) else None)
    if not cfg.prefs.get("orgName"):
        cfg.prefs["orgName"] = "Masjid"

    theme = THEMES.for_locale(int(cfg.prefs.get("theme", 0)),
                              cfg.prefs.get("locale", "english"))
    when = datetime(2026, 11, 27, 18, 10, 27)     # after Isha: tomorrow's Fajr
    for layout, size, module in (("portrait", (1080, 1920), render_portrait),
                                 ("landscape", (1920, 1080), render_landscape)):
        schedule, state, full = neo_display.frame(cfg, when, size, layout)
        check("%s: the frame is the timetable" % layout, state == "timetable")

        for name, maker in (("band", module.render_band),
                            ("clock", getattr(module, "render_clock", None))):
            if maker is None:
                check("%s: %s strip exists" % (layout, name), False, "missing")
                continue
            strip, placement = maker(schedule, theme)
            rect = (placement[0], placement[1],
                    placement[0] + strip.width, placement[1] + strip.height)
            check("%s: %s strip is inside the frame" % (layout, name),
                  rect[0] >= 0 and rect[1] >= 0 and rect[2] <= size[0]
                  and rect[3] <= size[1], str(rect))
            check("%s: %s strip is smaller than the frame" % (layout, name),
                  strip.width * strip.height < size[0] * size[1] // 8,
                  "%dx%d" % strip.size)
            ok, detail = compare(full.crop(rect), strip)
            check("%s: %s strip matches the frame at %s" % (layout, name, rect),
                  ok, detail)

        # The clock is the point of the second strip: it must actually differ
        # one second later, and the frame must agree.
        clock = getattr(module, "render_clock", None)
        if clock:
            later = when.replace(second=28)
            schedule_later = neo_display.build_schedule(cfg, later)
            strip_now, placement_now = clock(schedule, theme)
            strip_later, _ = clock(schedule_later, theme)
            rect = (placement_now[0], placement_now[1],
                    placement_now[0] + strip_now.width,
                    placement_now[1] + strip_now.height)
            _s, _state, frame_later = neo_display.frame(cfg, later, size, layout)
            check("%s: the clock strip ticks" % layout,
                  strip_now.tobytes() != strip_later.tobytes())
            ok, detail = compare(frame_later.crop(rect), strip_later)
            check("%s: the ticking clock matches the frame" % layout, ok, detail)

    print()
    if FAILURES:
        print("FAIL: %d case(s)" % len(FAILURES))
        return 1
    print("OK: every 1 Hz strip lands where the frame draws it")
    return 0


if __name__ == "__main__":
    sys.exit(main())

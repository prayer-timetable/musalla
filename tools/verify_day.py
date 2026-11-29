#!/usr/bin/env python3
"""Check the day rule: the table stays on today, only NEXT moves to tomorrow.

    python3 tools/verify_day.py

Until midnight the timetable keeps the current day's rows — a hall screen should
not swap the whole table to the next day's times the moment Isha passes. The
NEXT block does move on, labelled TOMORROW, and no row is highlighted once
today's last prayer has gone. This also checks the table closes with a rule
under its last row, as every divider above it does.
"""
import os
import sys
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))

import render_landscape  # noqa: E402
import render_portrait  # noqa: E402
from config import Config, DEFAULT_SETTINGS  # noqa: E402
from engine import Schedule, build_day  # noqa: E402
from strings import STRINGS  # noqa: E402
from themes import THEMES  # noqa: E402

FAILURES = []

SETTINGS = dict(DEFAULT_SETTINGS, **{
    "jamaahPerPrayer": [True, False, True, True, True, True],
    "jamaahMethods": ["afterthis", "", "afterthis", "afterthis", "afterthis",
                      "afterthis"],
    "jamaahOffsets": [[0, 15], [0, 0], [0, 10], [0, 10], [0, 5], [0, 10]],
    "jummuah1Enabled": False,
    "jummuah2Enabled": False,
})


def check(label, ok, detail=""):
    print("%-58s %s%s" % (label, "OK" if ok else "FAIL",
                          ("   " + detail) if detail else ""))
    if not ok:
        FAILURES.append(label)


def schedule_at(when):
    return Schedule(when, SETTINGS, "dublin", "english", STRINGS, {})


def runs(pixels, width, height, x0, x1, colour):
    """Horizontal lines of `colour` spanning the region, as (y, ...) runs."""
    hits = []
    step = 4
    span = range(x0, x1, step)
    need = int(len(list(span)) * 0.9)
    for y in range(height):
        row = sum(1 for x in span if pixels[x, y] == colour)
        if row >= need:
            hits.append(y)
    grouped, previous = [], None
    for y in hits:
        if previous is None or y - previous > 2:
            grouped.append(y)
        previous = y
    return grouped


def main():
    # 14:30 — a normal afternoon: everything is still today's.
    s = schedule_at(datetime(2026, 11, 27, 14, 30))
    check("14:30 next is today's Maghrib",
          s.next_prayer is not None and s.next_prayer.name == "maghrib",
          str(s.next_prayer))
    check("14:30 no TOMORROW", not s.is_tomorrow)
    check("14:30 a row is highlighted", s.next_index >= 0, str(s.next_index))
    check("14:30 rows are today's",
          s.prayers[0].prayer_time.date() == datetime(2026, 11, 27).date())
    check("14:30 no row is tagged tomorrow",
          not any(p.tomorrow for p in s.prayers))

    # 17:50 — Isha adhan 18:03, iqamah 18:13.
    s = schedule_at(datetime(2026, 11, 27, 17, 50))
    check("17:50 next is today's Isha",
          s.next_prayer is not None and s.next_prayer.name == "isha",
          str(s.next_prayer))
    check("17:50 not the iqamah yet", not s.next_is_jamaah_pending())
    check("17:50 counts to the adhan",
          s.target_time().strftime("%H:%M") == "18:03",
          s.target_time().strftime("%H:%M"))

    # 18:10 — inside the adhan→iqamah window.
    s = schedule_at(datetime(2026, 11, 27, 18, 10))
    check("18:10 still today's Isha", s.next_prayer.name == "isha"
          and not s.is_tomorrow)
    check("18:10 counts to the iqamah",
          s.next_is_jamaah_pending()
          and s.target_time().strftime("%H:%M") == "18:13",
          s.target_time().strftime("%H:%M"))

    # 18:20 — Isha has gone: NEXT is tomorrow's Fajr, and the first row is it.
    s = schedule_at(datetime(2026, 11, 27, 18, 20))
    check("18:20 next is tomorrow's Fajr", s.next_prayer.name == "fajr"
          and s.is_tomorrow, str(s.next_prayer))
    check("18:20 the first row is tomorrow's Fajr",
          s.prayers[0].prayer_time.date() == datetime(2026, 11, 28).date()
          and s.prayers[0].tomorrow, str(s.prayers[0]))
    check("18:20 the first row is the highlighted one",
          s.next_index == 0 and s.prayers[0] is s.next_prayer, str(s.next_index))
    check("18:20 the table and NEXT agree",
          s.prayers[0].prayer_time == s.next_prayer.prayer_time)
    check("18:20 the rest of the rows are today's",
          all(p.prayer_time.date() == datetime(2026, 11, 27).date()
              for p in s.prayers[1:]) and not any(p.tomorrow for p in s.prayers[1:]),
          ", ".join(str(p) for p in s.prayers[1:]))
    check("18:20 the countdown runs to tomorrow's Fajr",
          s.target_time() == s.next_prayer.prayer_time
          and s.count_down() > timedelta(hours=10),
          str(s.count_down()))

    # 23:59 — one minute before midnight, still today's table.
    s = schedule_at(datetime(2026, 11, 27, 23, 59))
    check("23:59 the first row is still tomorrow's Fajr",
          s.prayers[0].tomorrow
          and s.prayers[0].prayer_time.date() == datetime(2026, 11, 28).date())
    check("23:59 the rest is still today's",
          all(p.prayer_time.date() == datetime(2026, 11, 27).date()
              for p in s.prayers[1:]))
    check("23:59 still counting to tomorrow's Fajr", s.is_tomorrow)

    # 00:05 — the day has turned: the table is the new day, nothing special.
    s = schedule_at(datetime(2026, 11, 28, 0, 5))
    check("00:05 rows are the new day",
          s.prayers[0].prayer_time.date() == datetime(2026, 11, 28).date())
    check("00:05 next is today's Fajr",
          s.next_prayer.name == "fajr" and not s.is_tomorrow
          and s.next_index == 0)
    check("00:05 no row is tagged tomorrow",
          not any(p.tomorrow for p in s.prayers))

    # Sunday 23:59 — the table must not be tomorrow's Saturday-ish list.
    s = schedule_at(datetime(2026, 11, 29, 23, 59))
    check("23:59 keeps its own weekday rows",
          s.prayers[1].prayer_time.date() == datetime(2026, 11, 29).date())

    # ------------------------------------------------- the closing rule on the table
    cfg = Config(os.path.join(HERE, "..", "..", "resources", "musalla-demo",
                              "demo-config.json"))
    when = datetime(2026, 11, 27, 20, 15)
    s = schedule_at(when)

    for layout, size, module, palette_of in (
            ("portrait", (1080, 1920), render_portrait,
             lambda p: (p["rule"], p["accent"])),
            ("landscape", (1920, 1080), render_landscape,
             lambda p: (p["panel_rule"], p["accent"]))):
        theme = THEMES.for_locale(int(cfg.prefs.get("theme", 0)), "english")
        palette = module._palette(theme)
        image = module.render(s, theme, cfg.prefs).convert("RGB")
        pixels = image.load()

        if layout == "portrait":
            x0, x1 = 80, 1000
            first, bottom, gap = 858, 1800, 10
            row_h = min(140, int((bottom - first) / len(s.prayers)))
        else:
            x0, x1 = 1000, 1920 - 80
            first, bottom, gap = 154, 1010, 8
            row_h = int((bottom - first) / len(s.prayers))

        close_y = first + (len(s.prayers) - 1) * row_h + row_h - gap + 2
        ordinary, accent = palette_of(palette)
        lines = runs(pixels, image.width, image.height, x0, x1, ordinary)
        accents = runs(pixels, image.width, image.height, x0, x1, accent)
        near = [y for y in lines + accents if abs(y - close_y) <= 4]
        check("%s: the last row has a closing rule" % layout, bool(near),
              "close_y=%d lines=%s accent=%s" % (close_y, lines[-4:], accents))

        # And it is the *last* row: no divider below it other than that one.
        below = [y for y in lines + accents if y > close_y + 4]
        check("%s: nothing is drawn below the closing rule" % layout,
              not [y for y in below if y < (1920 if layout == "portrait" else 1080) - 120],
              str(below[:4]))

    print()
    if FAILURES:
        print("FAIL: %d case(s)" % len(FAILURES))
        return 1
    print("OK: the table keeps today, NEXT moves to tomorrow, the table closes")
    return 0


if __name__ == "__main__":
    sys.exit(main())

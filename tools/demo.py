#!/usr/bin/env python3
"""Render a labelled tour of musalla's states — no framebuffer, no root.

  python3 tools/demo.py                        # today, all states
  python3 tools/demo.py --date 2026-11-27      # a Friday (Jumu'ah)
  python3 tools/demo.py --out ../resources/musalla-demo
"""
import argparse
import os
import sys
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, "..", "app")
sys.path.insert(0, APP)

import render_landscape  # noqa: E402
import render_overlays  # noqa: E402
import render_portrait  # noqa: E402
import settings_panel  # noqa: E402
from config import Config  # noqa: E402
from engine import Schedule, build_day  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402
from strings import STRINGS  # noqa: E402
from themes import THEMES  # noqa: E402

PORTRAIT = (1080, 1920)
LANDSCAPE = (1920, 1080)


def schedule(cfg, when, locale=None, theme_index=None):
    sched = Schedule(when, cfg.settings, cfg.prefs.get("city", "dublin"),
                     locale or cfg.prefs.get("locale", "english"), STRINGS, cfg.prefs)
    theme = THEMES.for_locale(int(cfg.prefs.get("theme", 0) if theme_index is None else theme_index),
                              sched.locale)
    return sched, theme


def render_timetable(cfg, when, layout, locale=None, theme_index=None):
    sched, theme = schedule(cfg, when, locale, theme_index)
    renderer = render_landscape if layout == "landscape" else render_portrait
    size = LANDSCAPE if layout == "landscape" else PORTRAIT
    return sched, renderer.render(sched, theme, cfg.prefs), size


def render_state(cfg, when, layout, state, locale=None, theme_index=None):
    sched, theme = schedule(cfg, when, locale, theme_index)
    size = LANDSCAPE if layout == "landscape" else PORTRAIT
    if state == "countdown":
        return sched, render_overlays.render_countdown(size, sched, theme, cfg.prefs, 42), size
    if state == "in-progress":
        prayer = sched.overlay or sched.next_prayer
        return sched, render_overlays.render_in_progress(size, sched, theme, cfg.prefs, prayer), size
    if state == "power":
        return sched, render_overlays.render_power_save(size, sched), size
    renderer = render_landscape if layout == "landscape" else render_portrait
    return sched, renderer.render(sched, theme, cfg.prefs), size


def moments(cfg, day):
    """Moments that exercise every state, derived from the real timetable."""
    base = datetime(day.year, day.month, day.day)
    prayers = build_day(base, cfg.settings, cfg.prefs.get("city", "dublin"),
                        STRINGS.prayer_names(cfg.prefs.get("locale", "english")))
    out = []
    for prayer in prayers:
        if prayer.original_index == 1:
            continue
        begin = prayer.jamaah_time if prayer.is_jamaah_on else prayer.prayer_time
        out.append((begin - timedelta(minutes=25), "before-start"))
        out.append((begin - timedelta(seconds=42), "countdown"))
        out.append((begin + timedelta(minutes=3), "in-progress"))
    return out


def contact_sheet(frames, path, cols=4):
    if not frames:
        return
    thumb_w, caption_h, gap = 300, 40, 10
    thumbs = []
    for image, caption in frames:
        ratio = thumb_w / float(image.width)
        thumbs.append((image.convert("RGB").resize((thumb_w, int(image.height * ratio))),
                       caption))
    height = thumbs[0][0].height
    rows = (len(thumbs) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * thumb_w + (cols + 1) * gap,
                              rows * (height + caption_h) + (rows + 1) * gap + 34),
                      (14, 18, 26))
    draw = ImageDraw.Draw(sheet)
    try:
        tiny = ImageFont.truetype(os.path.join(APP, "fonts", "Lato-Regular.ttf"), 16)
        bold = ImageFont.truetype(os.path.join(APP, "fonts", "Lato-Bold.ttf"), 18)
    except OSError:
        tiny = bold = ImageFont.load_default()
    draw.text((gap, 10), "prayer-times musalla — state tour", font=bold, fill=(236, 240, 248))
    for index, (image, caption) in enumerate(thumbs):
        row, col = divmod(index, cols)
        x = gap + col * (thumb_w + gap)
        y = 34 + gap + row * (height + caption_h + gap)
        sheet.paste(image, (x, y))
        colour = (0, 190, 220) if "countdown" in caption or "progress" in caption \
            else (236, 240, 248)
        draw.text((x + 2, y + height + 10), caption, font=tiny, fill=colour)
    sheet.save(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", help="config.json to use for the tour")
    ap.add_argument("--date", help="YYYY-MM-DD (default: today)")
    ap.add_argument("--out", default="musalla-demo")
    ap.add_argument("--cols", type=int, default=4)
    ap.add_argument("--all-themes", action="store_true",
                    help="also render the timetable in every theme")
    args = ap.parse_args()

    cfg = Config(args.config)
    if not cfg.prefs.get("orgName"):
        cfg.prefs["orgName"] = "Masjid"
    if not any(cfg.settings.get("jamaahPerPrayer")):
        cfg.settings["jamaahPerPrayer"] = [True, False, True, True, True, True]

    day = (datetime.strptime(args.date, "%Y-%m-%d").date() if args.date
           else datetime.now().date())
    os.makedirs(args.out, exist_ok=True)
    frames = []

    # Portrait + landscape timetables
    for layout in ("portrait", "landscape"):
        sched, image, size = render_timetable(cfg, datetime.combine(day, datetime.min.time())
                                              .replace(hour=14, minute=30), layout)
        name = "%s-timetable.png" % layout
        image.save(os.path.join(args.out, name))
        frames.append((image, "%s timetable  %s" % (layout, sched.next_prayer)))

    # Every state at the first two congregations
    for when, label in moments(cfg, day)[:8]:
        layout = "portrait" if label != "countdown" else "portrait"
        state = "timetable" if label == "before-start" else label
        sched, image, size = render_state(cfg, when, layout, state)
        name = "%s-%s-%s.png" % (when.strftime("%H%M"), state, layout)
        image.save(os.path.join(args.out, name))
        frames.append((image, "%s %s %s" % (when.strftime("%H:%M"), state, layout)))

    # Landscape states
    for when, label in (moments(cfg, day)[1:2] + moments(cfg, day)[2:3]):
        state = "countdown" if label == "countdown" else "in-progress"
        sched, image, size = render_state(cfg, when, "landscape", state)
        image.save(os.path.join(args.out, "landscape-%s.png" % state))
        frames.append((image, "%s %s landscape" % (when.strftime("%H:%M"), state)))

    # Locales and themes
    when = datetime.combine(day, datetime.min.time()).replace(hour=14, minute=30)
    for locale in ("arabic", "bosnian"):
        sched, image, size = render_timetable(cfg, when, "portrait", locale=locale)
        image.save(os.path.join(args.out, "portrait-%s.png" % locale))
        frames.append((image, "portrait %s" % locale))

    if args.all_themes:
        portrait_sheet, landscape_sheet = [], []
        for index in range(len(THEMES.themes)):
            theme = THEMES.by_index(index)
            for layout, sheet in (("portrait", portrait_sheet),
                                  ("landscape", landscape_sheet)):
                sched, image, size = render_timetable(cfg, when, layout, theme_index=index)
                image.save(os.path.join(args.out, "theme-%02d-%s-%s.png"
                                        % (index, theme.name.lower(), layout)))
                sheet.append((image, theme.name))
                frames.append((image, "theme %s %s" % (theme.name, layout)))
        contact_sheet(portrait_sheet, os.path.join(args.out, "themes-portrait.png"), 5)
        contact_sheet(landscape_sheet, os.path.join(args.out, "themes-landscape.png"), 4)

    # After the last prayer: today's table stays, NEXT moves to tomorrow.
    last = build_day(datetime.combine(day, datetime.min.time()), cfg.settings,
                     cfg.prefs.get("city", "dublin"),
                     STRINGS.prayer_names(cfg.prefs.get("locale", "english")))[5]
    after = (last.jamaah_time if last.is_jamaah_on else last.prayer_time) \
        + timedelta(minutes=20)
    sched, image, size = render_timetable(cfg, after, "portrait")
    image.save(os.path.join(args.out, "after-last.png"))
    frames.append((image, "after Isha %s — NEXT tomorrow" % after.strftime("%H:%M")))

    # The settings screen itself, opened with Space on a keyboard at the panel.
    for layout, size in (("portrait", PORTRAIT), ("landscape", LANDSCAPE)):
        theme = THEMES.for_locale(int(cfg.prefs.get("theme", 0)),
                                  cfg.prefs.get("locale", "english"))
        panel = settings_panel.SettingsPanel(
            cfg, size, theme, cfg.prefs.get("locale", "english"))
        image = panel.render(when)
        image.save(os.path.join(args.out, "settings-%s.png" % layout))
        frames.append((image, "settings %s (Space)" % layout))

    # A 90° panel sample (a TV mounted sideways)
    sched, image, size = render_timetable(cfg, when, "portrait")
    image.rotate(90, expand=True).save(os.path.join(args.out, "portrait-rotated-90.png"))

    contact_sheet(frames, os.path.join(args.out, "tour.png"), args.cols)
    print("%d frames + %s" % (len(frames), os.path.join(args.out, "tour.png")))
    return 0


if __name__ == "__main__":
    sys.exit(main())

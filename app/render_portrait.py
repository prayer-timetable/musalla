"""Portrait layout (1080 x 1920) — minimal ICCI look, theme colours."""
from datetime import timedelta

from hijri import format_date, from_gregorian
from render_common import (digital, fit, font, font_for, measure, new_canvas, rule, text)
from themes import ScreenPalette
from strings import STRINGS, overlay_mobile_lines, overlay_reason_lines

W, H = 1080, 1920
MARGIN = 80
BAND_Y, BAND_H = 618, 84


def _title(value, locale):
    """The app shows names in sentence case; Arabic has no case."""
    return value if locale == "arabic" else value[:1].upper() + value[1:]


def _palette(theme):
    """Theme colours with every text/background pair contrast-checked."""
    p = ScreenPalette.from_theme(theme)
    return {
        "bg": p.bg,
        "fg": p.fg,
        "muted": p.muted,
        "accent": p.accent_text,
        "accent_bar": p.accent_bar,
        "highlight_bg": p.highlight_bg,
        "highlight_border": p.highlight_border,
        "highlight_fg": p.highlight_fg,
        "highlight_muted": p.highlight_muted,
        "rule": p.rule,
    }


def _header(draw, schedule, palette, settings):
    org = (settings.get("orgName") or "").strip()
    text(draw, (MARGIN, 58), org.upper() if org else "PRAYER TIMES",
         font("Lato-Bold", 26), palette["muted"])
    text(draw, (MARGIN, 92), "Prayer Times" if org else STRINGS.terms(schedule.locale)["prayer"].title(),
         font("Lato-Black", 44), palette["fg"])

    locale = schedule.locale
    month_short, _ = STRINGS.gregorian(locale, schedule.now.month)
    weekday = schedule.now.strftime("%A")
    date_line = ("%s, %d %s %d" % (weekday, schedule.now.day, month_short,
                                   schedule.now.year)
                 if locale != "arabic" else
                 "%d %s %d" % (schedule.now.day, month_short, schedule.now.year))

    # Date and the live clock share the row; the clock keeps seconds so it is
    # readable at a glance from the back of the hall.
    text(draw, (MARGIN, 158), date_line, font(font_for(locale), 36), palette["fg"])
    text(draw, (W - MARGIN, 154), schedule.now.strftime("%H:%M:%S"),
         font("Lato-Bold", 38), palette["fg"], anchor="ra")

    hijri = from_gregorian(*_hijri_shift(schedule))
    text(draw, (MARGIN, 208), format_date(hijri, "d MMMM yyyy", locale),
         font("NotoNaskhArabic" if locale == "arabic" else "Lato-Regular", 28),
         palette["muted"], direction="rtl" if locale == "arabic" else None)
    rule(draw, MARGIN, 252, W - MARGIN, palette["accent"], 5)


def _hijri_shift(schedule):
    shifted = schedule.now + timedelta(days=int(schedule.settings.get("hijriOffset", 0)))
    return shifted.year, shifted.month, shifted.day


def _next_block(draw, schedule, palette, settings):
    prayer = schedule.next_prayer
    if prayer is None:
        text(draw, (MARGIN, 360), "No timetable data", font("Lato-Black", 64), palette["fg"])
        return

    tomorrow = prayer.prayer_time.date() != schedule.now.date()
    label = "NEXT · TOMORROW" if tomorrow else "NEXT"
    text(draw, (MARGIN, 336), label, font("Lato-Bold", 26), palette["accent"])

    hero = _title(prayer.name, schedule.locale)
    name_font = fit(draw, hero, font_for(schedule.locale, "black"), 76, 36, W - 2 * MARGIN)
    text(draw, (MARGIN, 366), hero, name_font, palette["fg"])

    pending = prayer.is_jamaah_on and schedule.next_is_jamaah_pending()
    target = prayer.jamaah_time if pending else prayer.prayer_time
    text(draw, (MARGIN, 456), target.strftime("%H:%M"),
         font("Lato-Black", 96), palette["fg"])

    detail = "%s %s" % (_title(prayer.name, schedule.locale),
                        STRINGS.terms(schedule.locale)["iqamah"] if pending
                        else STRINGS.terms(schedule.locale)["adhan"])
    if tomorrow:
        detail += "   ·   %s %d %s" % (
            prayer.prayer_time.strftime("%a"), prayer.prayer_time.day,
            prayer.prayer_time.strftime("%b"))
    text(draw, (MARGIN, 722), detail, font(font_for(schedule.locale), 26), palette["muted"])


def band_image(schedule, palette):
    """The 1 Hz strip: countdown, progress bar and wall clock."""
    from render_common import new_canvas

    image, draw = new_canvas((W, BAND_H), palette["bg"])
    # "IN" matters: an unlabelled 12:08:32 next to a bare clock reads as a
    # time, which had people expecting Dhuhr at 12:08 when the next prayer was
    # tomorrow's Fajr.
    label = "IN " + digital(schedule.count_down())
    text(draw, (MARGIN, 6), label, font("Lato-Bold", 46), palette["accent"])

    # progress bar under the strip
    bar_y = BAND_H - 10
    draw.rectangle([MARGIN, bar_y, W - MARGIN, bar_y + 6], fill=palette["rule"])
    percent = schedule.percentage() / 100.0
    draw.rectangle([MARGIN, bar_y, MARGIN + int((W - 2 * MARGIN) * percent), bar_y + 6],
                   fill=palette["accent"])
    return image


def _table(draw, schedule, palette, terms):
    rows = schedule.prayers
    if not rows:
        return
    jamaah_on = any(row.is_jamaah_on for row in rows)

    top = 800
    col_adhan = 660 if jamaah_on else W - MARGIN
    col_iqamah = W - MARGIN

    for label, x, anchor in (("PRAYER", MARGIN, "la"),
                             ("ADHAN", col_adhan, "ra"),
                             ("IQAMAH", col_iqamah, "ra")):
        if label == "IQAMAH" and not jamaah_on:
            continue
        text(draw, (x, top), label, font("Lato-Bold", 26), palette["muted"], anchor=anchor)
    rule(draw, MARGIN, top + 42, W - MARGIN, palette["rule"], 2)

    first = top + 58
    bottom = 1800
    row_h = min(140, int((bottom - first) / max(1, len(rows))))
    gap = 10                                     # space for the divider

    for index, prayer in enumerate(rows):
        row_top = first + index * row_h
        row_bottom = row_top + row_h - gap
        centre = (row_top + row_bottom) / 2.0     # text is anchored to the middle
        is_next = index == schedule.next_index and not schedule.is_tomorrow
        colour = palette["highlight_fg"] if is_next else palette["fg"]
        if is_next:
            draw.rounded_rectangle([MARGIN - 20, row_top, W - MARGIN + 20, row_bottom],
                                   radius=22, fill=palette["highlight_bg"],
                                   outline=palette["highlight_border"], width=3)
            draw.rectangle([MARGIN - 20, row_top, MARGIN - 10, row_bottom],
                           fill=palette["accent_bar"])

        name = prayer.name if schedule.locale == "arabic" else prayer.name.upper()
        text(draw, (MARGIN, centre), name, font(font_for(schedule.locale), 48),
             colour, anchor="lm")

        text(draw, (col_adhan, centre), prayer.prayer_time.strftime("%H:%M"),
             font("Lato-Bold", 48), colour, anchor="rm")

        if jamaah_on:
            value = prayer.jamaah_time.strftime("%H:%M") if prayer.is_jamaah_on else "--"
            text(draw, (col_iqamah, centre), value, font("Lato-Regular", 48),
                 colour if prayer.is_jamaah_on else
                 (palette["highlight_muted"] if is_next else palette["muted"]),
                 anchor="rm")

        if index < len(rows) - 1:
            rule(draw, MARGIN, row_bottom + 2, W - MARGIN, palette["rule"], 2)


def _footer(draw, schedule, palette):
    rule(draw, MARGIN, 1812, W - MARGIN, palette["rule"], 2)
    terms = STRINGS.terms(schedule.locale)
    today = terms["today"].capitalize() if not schedule.is_tomorrow else terms["tomorrow"].capitalize()
    text(draw, (MARGIN, 1830), "%s @ %s" % (today, schedule.city_name.capitalize()),
         font(font_for(schedule.locale), 26), palette["muted"])
    right = "Prayer Times Ireland"
    width, _ = measure(draw, right, font("Lato-Regular", 24))
    text(draw, (W - MARGIN - width, 1832), right, font("Lato-Regular", 24), palette["muted"])


def render(schedule, theme, settings):
    palette = _palette(theme)
    image, draw = new_canvas((W, H), palette["bg"])
    terms = STRINGS.terms(schedule.locale)
    _header(draw, schedule, palette, settings)
    _next_block(draw, schedule, palette, settings)
    image.paste(band_image(schedule, palette), (0, BAND_Y))
    _table(draw, schedule, palette, terms)
    _footer(draw, schedule, palette)
    return image


def render_band(schedule, theme):
    return band_image(schedule, _palette(theme)), (0, BAND_Y)

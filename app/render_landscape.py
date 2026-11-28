"""Landscape layout (1920 x 1080) — split screen, timetable on the right half.

Left  : organisation, dates, live clock, next prayer, countdown.
Right : the timetable, full height, next row highlighted.
"""
from datetime import timedelta

from hijri import format_date, from_gregorian
from render_common import (column_words, countdown_label, date_line, fit, font,
                           font_for, header_lines, measure, new_canvas,
                           next_label, rule, text, ui)
from strings import STRINGS
from themes import ScreenPalette

W, H = 1920, 1080
MARGIN = 80
LEFT_RIGHT = 940          # left panel right edge
PANEL_X = 1000            # right panel content start
PANEL_R = W - MARGIN
BAND_Y, BAND_H = 700, 96


def _title(value, locale):
    """The app shows names in sentence case; Arabic has no case."""
    return value if locale == "arabic" else value[:1].upper() + value[1:]


def _palette(theme):
    """Left panel uses the theme canvas; the right half a stepped companion tone."""
    p = ScreenPalette.from_theme(theme)
    return {
        "bg": p.bg,
        "fg": p.fg,
        "muted": p.muted,
        "accent": p.accent_text,
        "accent_bar": p.accent_bar,
        "rule": p.rule,
        "panel": p.panel,
        "panel_fg": p.panel_fg,
        "panel_muted": p.panel_muted,
        "panel_rule": p.panel_rule,
    }


def _hijri_date(schedule):
    shifted = schedule.now + timedelta(days=int(schedule.settings.get("hijriOffset", 0)))
    return from_gregorian(shifted.year, shifted.month, shifted.day)


def _left(draw, schedule, palette, settings):
    locale = schedule.locale
    top, title = header_lines(schedule, settings)
    rtl = "rtl" if locale == "arabic" else None
    text(draw, (MARGIN, 56), top, font(font_for(locale, "bold"), 26),
         palette["muted"], direction=rtl)
    text(draw, (MARGIN, 90), title, font(font_for(locale, "black"), 44),
         palette["fg"], direction=rtl)

    text(draw, (MARGIN, 158), date_line(schedule), font(font_for(locale), 32),
         palette["fg"], direction="rtl" if locale == "arabic" else None)
    text(draw, (MARGIN, 202), format_date(_hijri_date(schedule), "d MMMM yyyy", locale),
         font("NotoNaskhArabic" if locale == "arabic" else "Lato-Regular", 26),
         palette["muted"], direction="rtl" if locale == "arabic" else None)
    rule(draw, MARGIN, 250, LEFT_RIGHT, palette["accent"], 5)

    # live clock
    text(draw, (MARGIN, 282), schedule.now.strftime("%H:%M:%S"),
         font("Lato-Black", 132), palette["fg"])

    prayer = schedule.next_prayer
    if prayer is None:
        text(draw, (MARGIN, 640), ui(schedule, "no_data"),
             font("Lato-Black", 56), palette["fg"])
        return

    text(draw, (MARGIN, 476), next_label(schedule),
         font(font_for(schedule.locale, "bold"), 24), palette["accent"],
         direction="rtl" if schedule.locale == "arabic" else None)

    # The iqamah qualifier lives in the title ("Jummuah 1 Iqamah"); there is no
    # separate caption line under the progress bar.
    pending = prayer.is_jamaah_on and schedule.next_is_jamaah_pending()
    hero = _title(prayer.name, schedule.locale)
    if pending:
        hero += " " + _title(STRINGS.terms(locale)["iqamah"], schedule.locale)
    name_font = fit(draw, hero, font_for(schedule.locale, "black"), 76, 30,
                    LEFT_RIGHT - MARGIN)
    text(draw, (MARGIN, 506), hero, name_font, palette["fg"])

    target = prayer.jamaah_time if pending else prayer.prayer_time
    text(draw, (MARGIN, 586), target.strftime("%H:%M"),
         font("Lato-Black", 96), palette["fg"])

    terms = STRINGS.terms(locale)
    # The footer names the day the table shows; that is the current day until
    # midnight, whatever the NEXT block is counting to.
    today = terms["today"].capitalize()
    text(draw, (MARGIN, 1010), "%s @ %s" % (today, schedule.city_name.capitalize()),
         font(font_for(schedule.locale), 26), palette["muted"])


def band_image(schedule, palette):
    image, draw = new_canvas((LEFT_RIGHT - MARGIN, BAND_H), palette["bg"])
    label = countdown_label(schedule)
    text(draw, (0, 6), label, font(font_for(schedule.locale, "bold"), 48),
         palette["accent"],
         direction="rtl" if schedule.locale == "arabic" else None)

    bar_y = BAND_H - 12
    width = LEFT_RIGHT - MARGIN
    draw.rectangle([0, bar_y, width, bar_y + 8], fill=palette["rule"])
    draw.rectangle([0, bar_y, int(width * schedule.percentage() / 100.0), bar_y + 8],
                   fill=palette["accent"])
    return image


def _right(draw, schedule, palette):
    """Timetable panel: the whole right half."""
    rows = schedule.prayers
    if not rows:
        return
    jamaah_on = any(row.is_jamaah_on for row in rows)

    # panel background and divider
    draw.rectangle([LEFT_RIGHT + 20, 0, W, H], fill=palette["panel"])
    draw.rectangle([LEFT_RIGHT + 20, 0, LEFT_RIGHT + 24, H], fill=palette["accent_bar"])

    col_adhan = 1560 if jamaah_on else PANEL_R
    col_iqamah = PANEL_R

    top = 84
    prayer_word, adhan_word, iqamah_word = column_words(schedule)
    # Same as portrait: ADHAN centred over its right-aligned times.
    sample = rows[0].prayer_time.strftime("%H:%M")
    adhan_centre = col_adhan - measure(draw, sample, font("Lato-Bold", 46))[0] / 2.0
    for label, x, anchor, shown in ((prayer_word, PANEL_X, "la", True),
                                    (adhan_word, adhan_centre, "ma", True),
                                    (iqamah_word, col_iqamah, "ra", jamaah_on)):
        if not shown:
            continue
        text(draw, (x, top), label, font(font_for(schedule.locale), 24),
             palette["panel_muted"], anchor=anchor)
    rule(draw, PANEL_X, top + 40, PANEL_R, palette["panel_rule"], 2)

    first = top + 70
    bottom = H - 70
    row_h = int((bottom - first) / max(1, len(rows)))

    next_row = schedule.next_index
    header_rule = top + 40

    for index, prayer in enumerate(rows):
        row_top = first + index * row_h
        row_bottom = row_top + row_h - 8
        centre = (row_top + row_bottom) / 2.0
        is_next = index == next_row
        colour = palette["accent"] if is_next else palette["panel_fg"]

        row_name = prayer.name if schedule.locale == "arabic" else prayer.name.upper()
        name_font = font(font_for(schedule.locale), 46)
        text(draw, (PANEL_X, centre), row_name, name_font, colour, anchor="lm")
        if prayer.tomorrow:
            terms = STRINGS.terms(schedule.locale)
            offset = measure(draw, row_name, name_font)[0] + 16
            text(draw, (PANEL_X + offset, centre + 2),
                 terms["tomorrow"].upper(),
                 font(font_for(schedule.locale, "bold"), 22), palette["panel_muted"],
                 anchor="lm")

        text(draw, (col_adhan, centre), prayer.prayer_time.strftime("%H:%M"),
             font("Lato-Bold", 46), colour, anchor="rm")

        if jamaah_on:
            value = prayer.jamaah_time.strftime("%H:%M") if prayer.is_jamaah_on else "--"
            text(draw, (col_iqamah, centre), value, font("Lato-Regular", 46),
                 colour if prayer.is_jamaah_on else palette["panel_muted"],
                 anchor="rm")

        if index < len(rows) - 1 and index not in (next_row - 1, next_row):
            rule(draw, PANEL_X, row_bottom + 2, PANEL_R, palette["panel_rule"], 2)

    if next_row >= 0:
        top_y = header_rule if next_row == 0 else \
            first + (next_row - 1) * row_h + row_h - 8 + 2
        bottom_y = first + next_row * row_h + row_h - 8 + 2
        rule(draw, PANEL_X, top_y, PANEL_R, palette["accent"], 2)
        rule(draw, PANEL_X, bottom_y, PANEL_R, palette["accent"], 2)

    # Close the panel's table under its last row too.
    if next_row != len(rows) - 1:
        rule(draw, PANEL_X, first + (len(rows) - 1) * row_h + row_h - 8 + 2,
             PANEL_R, palette["panel_rule"], 2)


def render(schedule, theme, settings):
    palette = _palette(theme)
    image, draw = new_canvas((W, H), palette["bg"])
    _left(draw, schedule, palette, settings)
    image.paste(band_image(schedule, palette), (MARGIN, BAND_Y))
    _right(draw, schedule, palette)
    return image


def render_band(schedule, theme):
    palette = _palette(theme)
    return band_image(schedule, palette), (MARGIN, BAND_Y)


CLOCK_FONT = 132
CLOCK_TOP_Y = 282
CLOCK_PAD = 12


def clock_rect(schedule):
    """The big clock's box: seconds tick, so it needs its own repaint."""
    _probe, draw = new_canvas((2, 2), (0, 0, 0))
    width, height = measure(draw, schedule.now.strftime("%H:%M:%S"),
                            font("Lato-Black", CLOCK_FONT))
    return (MARGIN - CLOCK_PAD,
            CLOCK_TOP_Y - CLOCK_PAD,
            int(MARGIN + width + CLOCK_PAD),
            int(CLOCK_TOP_Y + height + CLOCK_PAD))


def render_clock(schedule, theme):
    palette = _palette(theme)
    x0, y0, x1, y1 = clock_rect(schedule)
    image, draw = new_canvas((x1 - x0, y1 - y0), palette["bg"])
    text(draw, (CLOCK_PAD, CLOCK_PAD), schedule.now.strftime("%H:%M:%S"),
         font("Lato-Black", CLOCK_FONT), palette["fg"])
    return image, (x0, y0, x1, y1)

"""Portrait layout (1080 x 1920) — minimal ICCI look, theme colours."""
from datetime import timedelta

from hijri import format_date, from_gregorian
from render_common import (column_words, countdown_label, date_line, fit, font,
                           font_for, header_lines, measure, new_canvas,
                           next_label, rule, text, ui)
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
        "rule": p.rule,
    }


def _header(draw, schedule, palette, settings):
    locale = schedule.locale
    top, title = header_lines(schedule, settings)
    rtl = "rtl" if locale == "arabic" else None
    text(draw, (MARGIN, 58), top, font(font_for(locale, "bold"), 26),
         palette["muted"], direction=rtl)
    text(draw, (MARGIN, 92), title, font(font_for(locale, "black"), 44),
         palette["fg"], direction=rtl)

    # Date and the live clock share the row; the clock keeps seconds so it is
    # readable at a glance from the back of the hall.
    text(draw, (MARGIN, 158), date_line(schedule), font(font_for(locale), 36),
         palette["fg"], direction="rtl" if locale == "arabic" else None)
    # Big enough to read across the hall: centred on the date/Hijri pair.
    text(draw, (W - MARGIN, 196), schedule.now.strftime("%H:%M:%S"),
         font("Lato-Black", 64), palette["fg"], anchor="rm")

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
        text(draw, (MARGIN, 360), ui(schedule, "no_data"),
             font("Lato-Black", 64), palette["fg"])
        return

    text(draw, (MARGIN, 336), next_label(schedule),
         font(font_for(schedule.locale, "bold"), 26), palette["accent"],
         direction="rtl" if schedule.locale == "arabic" else None)

    # While the iqamah is pending it belongs in the title, e.g.
    # "Jummuah 1 Iqamah" — no separate qualifier line under the bar.
    pending = prayer.is_jamaah_on and schedule.next_is_jamaah_pending()
    hero = _title(prayer.name, schedule.locale)
    if pending:
        hero += " " + _title(STRINGS.terms(schedule.locale)["iqamah"],
                             schedule.locale)
    name_font = fit(draw, hero, font_for(schedule.locale, "black"), 76, 32,
                    W - 2 * MARGIN)
    text(draw, (MARGIN, 366), hero, name_font, palette["fg"])

    target = prayer.jamaah_time if pending else prayer.prayer_time
    text(draw, (MARGIN, 456), target.strftime("%H:%M"),
         font("Lato-Black", 96), palette["fg"])


def band_image(schedule, palette):
    """The 1 Hz strip: countdown, progress bar and wall clock."""
    from render_common import new_canvas

    image, draw = new_canvas((W, BAND_H), palette["bg"])
    # "IN" matters: an unlabelled 12:08:32 next to a bare clock reads as a
    # time, which had people expecting Dhuhr at 12:08 when the next prayer was
    # tomorrow's Fajr.
    label = countdown_label(schedule)
    text(draw, (MARGIN, 6), label, font(font_for(schedule.locale, "bold"), 46),
         palette["accent"],
         direction="rtl" if schedule.locale == "arabic" else None)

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

    prayer_word, adhan_word, iqamah_word = column_words(schedule)
    # ADHAN is centred over the times it labels. The times are right-aligned at
    # col_adhan, so their centre is half a time-width to the left of that edge.
    sample = rows[0].prayer_time.strftime("%H:%M")
    adhan_centre = col_adhan - measure(draw, sample, font("Lato-Bold", 48))[0] / 2.0
    for label, x, anchor, shown in ((prayer_word, MARGIN, "la", True),
                                    (adhan_word, adhan_centre, "ma", True),
                                    (iqamah_word, col_iqamah, "ra", jamaah_on)):
        if not shown:
            continue
        text(draw, (x, top), label, font(font_for(schedule.locale), 26),
             palette["muted"], anchor=anchor)
    rule(draw, MARGIN, top + 42, W - MARGIN, palette["rule"], 2)

    first = top + 58
    bottom = 1800
    row_h = min(140, int((bottom - first) / max(1, len(rows))))
    gap = 10                                     # space for the divider

    next_row = schedule.next_index
    header_rule = top + 42

    for index, prayer in enumerate(rows):
        row_top = first + index * row_h
        row_bottom = row_top + row_h - gap
        centre = (row_top + row_bottom) / 2.0     # text is anchored to the middle
        is_next = index == next_row
        colour = palette["accent"] if is_next else palette["fg"]

        name = prayer.name if schedule.locale == "arabic" else prayer.name.upper()
        name_font = font(font_for(schedule.locale), 48)
        text(draw, (MARGIN, centre), name, name_font, colour, anchor="lm")
        if prayer.tomorrow:
            # The table is today's, except this row: the Fajr the countdown is
            # running to. Say so on the row rather than only in the NEXT block.
            offset = measure(draw, name, name_font)[0] + 18
            text(draw, (MARGIN + offset, centre + 2),
                 terms["tomorrow"].upper(),
                 font(font_for(schedule.locale, "bold"), 24), palette["muted"],
                 anchor="lm")

        text(draw, (col_adhan, centre), prayer.prayer_time.strftime("%H:%M"),
             font("Lato-Bold", 48), colour, anchor="rm")

        if jamaah_on:
            value = prayer.jamaah_time.strftime("%H:%M") if prayer.is_jamaah_on else "--"
            text(draw, (col_iqamah, centre), value, font("Lato-Regular", 48),
                 colour if prayer.is_jamaah_on else palette["muted"], anchor="rm")

        # The next row's own rules are drawn in the accent colour below, so the
        # ordinary divider is skipped on both of its edges.
        if index < len(rows) - 1 and index not in (next_row - 1, next_row):
            rule(draw, MARGIN, row_bottom + 2, W - MARGIN, palette["rule"], 2)

    if next_row >= 0:
        top_y = header_rule if next_row == 0 else \
            first + (next_row - 1) * row_h + row_h - gap + 2
        bottom_y = first + next_row * row_h + row_h - gap + 2
        rule(draw, MARGIN, top_y, W - MARGIN, palette["accent"], 2)
        rule(draw, MARGIN, bottom_y, W - MARGIN, palette["accent"], 2)

    # Close the table under the last row, like every divider above it (the last
    # row used to be left hanging open).
    if next_row != len(rows) - 1:
        rule(draw, MARGIN, first + (len(rows) - 1) * row_h + row_h - gap + 2,
             W - MARGIN, palette["rule"], 2)


def _footer(draw, schedule, palette):
    # No rule of its own: the table now closes itself under the last row, and a
    # second line 24 px lower read as a mistake.
    terms = STRINGS.terms(schedule.locale)
    # The footer names the day the table shows; that is the current day until
    # midnight, whatever the NEXT block is counting to.
    today = terms["today"].capitalize()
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


CLOCK_FONT = 64
CLOCK_CENTRE_Y = 196
# The strip's box: the right end of the date row, clear of the accent rule at
# y=252. Fixed rather than measured from the glyphs, because a "rm" anchor
# centres on the em box — so centring the strip on the bbox height lands a few
# pixels off and the clock visibly jumps when the frame repaints.
CLOCK_BOX = (700, 140, W - MARGIN + 12, 250)


def clock_rect(schedule):
    """Where the header clock sits, so it can be repainted on its own."""
    return CLOCK_BOX


def render_clock(schedule, theme):
    palette = _palette(theme)
    x0, y0, x1, y1 = CLOCK_BOX
    image, draw = new_canvas((x1 - x0, y1 - y0), palette["bg"])
    text(draw, (x1 - x0 - 12, CLOCK_CENTRE_Y - y0),
         schedule.now.strftime("%H:%M:%S"), font("Lato-Black", CLOCK_FONT),
         palette["fg"], anchor="rm")
    return image, CLOCK_BOX

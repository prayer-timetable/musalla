"""Full-screen overlays: pre-prayer countdown, in-progress, power save.

Both text overlays always draw light-on-dark through `OverlayPalette`, which is
the same rule the Flutter app got in 0.4.5 — a hall screen must not glow.
"""
from datetime import timedelta

from render_common import (blend, fit, font, font_for, icon_phone_off, measure,
                           new_canvas, text, ui)
from strings import (STRINGS, overlay_countdown_lines, overlay_mobile_lines,
                     overlay_reason_lines)
from themes import OverlayPalette


def _lines(draw, lines, centre_x, start_y, size, colour, max_width, gap=16):
    """Draw a stack of overlay lines, honouring RTL and per-line fonts."""
    y = start_y
    for line in lines:
        family = "NotoNaskhArabic" if line["fontFamily"] == "NotoNaskhArabic" else (
            "NotoSansBengali" if line["fontFamily"] == "NotoSansBengali" else "Lato-Black")
        fnt = fit(draw, line["text"], family, size, 22, max_width,
                  "rtl" if line["direction"] == "rtl" else None)
        _, height = measure(draw, line["text"], fnt,
                            "rtl" if line["direction"] == "rtl" else None)
        text(draw, (centre_x, y), line["text"], fnt, colour, anchor="ma",
             direction="rtl" if line["direction"] == "rtl" else None)
        y += height + gap
    return y


def format_seconds(seconds):
    """The pre-prayer overlay shows plain seconds 59..0, like the app."""
    return str(max(0, int(seconds)))


def render_countdown(size, schedule, theme, settings, seconds):
    """`PrayerBeginOverlay`: last 60 s before the prayer begins."""
    palette = OverlayPalette.from_colors(theme.colors)
    width, height = size
    image, draw = new_canvas(size, palette.background)
    locale = schedule.locale
    terms = STRINGS.terms(locale)
    extra = bool(settings.get("extraOverlayLanguages"))
    org = (settings.get("orgName") or "").strip()

    text(draw, (width // 2, 60),
         org.upper() if org else ui(schedule, "prayer_times").upper(),
         font(font_for(locale, "bold"), max(20, width // 42)), palette.accent,
         anchor="ma", direction="rtl" if locale == "arabic" else None)

    lines = overlay_countdown_lines(locale, extra)
    _lines(draw, lines, width // 2, int(height * 0.26), 56 if not extra else 48,
           palette.foreground, width - 160)

    text(draw, (width // 2, int(height * 0.44)), format_seconds(seconds),
         font("Lato-Black", 220), palette.foreground, anchor="ma")

    prayer = schedule.next_prayer
    if prayer is not None:
        name = prayer.name if locale == "arabic" else prayer.name[:1].upper() + prayer.name[1:]
        text(draw, (width // 2, int(height * 0.62)), name,
             font("NotoNaskhArabic" if locale == "arabic" else "Lato-Black", 64),
             palette.accent, anchor="ma")

    text(draw, (width // 2, height - 70), "%s @ %s" % (
        terms["today"].capitalize(), schedule.city_name.capitalize()),
         font(font_for(locale), 28), palette.accent, anchor="ma",
         direction="rtl" if locale == "arabic" else None)
    return image


def render_in_progress(size, schedule, theme, settings, prayer):
    """`MobileOffOverlay`: 10 minutes from iqamah, phones-off + prayer name."""
    palette = OverlayPalette.from_colors(theme.colors)
    width, height = size
    image, draw = new_canvas(size, palette.background)
    locale = schedule.locale
    terms = STRINGS.terms(locale)
    extra = bool(settings.get("extraOverlayLanguages"))
    org = (settings.get("orgName") or "").strip()

    text(draw, (width // 2, 56),
         org.upper() if org else ui(schedule, "prayer_times").upper(),
         font(font_for(locale, "bold"), max(20, width // 44)), palette.accent,
         anchor="ma", direction="rtl" if locale == "arabic" else None)
    text(draw, (width - 60, 56), schedule.now.strftime("%H:%M"),
         font("Lato-Bold", 34), palette.accent, anchor="ra")

    icon_phone_off(draw, width // 2, int(height * 0.20),
                   max(90, width // 9), palette.foreground)

    messages = overlay_mobile_lines(locale, extra)
    _lines(draw, messages, width // 2, int(height * 0.31), 46 if not extra else 40,
           palette.foreground, width - 140, gap=10)

    number = ""
    jummuah_name = prayer.name
    if prayer.is_jummuah:
        parts = prayer.name.rsplit(" ", 1)
        if parts and parts[-1].isdigit():
            number, jummuah_name = parts[-1], parts[0]
    reasons = overlay_reason_lines(
        locale, extra, prayer.original_index, prayer.is_jummuah,
        jummuah_number=number, localized_jummuah_name=prayer.name)
    _lines(draw, reasons, width // 2, int(height * 0.63), 52 if not extra else 44,
           palette.accent, width - 140, gap=10)

    text(draw, (width // 2, height - 76),
         "%s %s" % (terms["iqamah"].capitalize(), prayer.jamaah_time.strftime("%H:%M")),
         font(font_for(locale), 28), palette.foreground, anchor="ma",
         direction="rtl" if locale == "arabic" else None)
    return image


def render_power_save(size, schedule):
    """All black: the panel is about to be blanked by the sink."""
    image, _ = new_canvas(size, (0, 0, 0))
    return image

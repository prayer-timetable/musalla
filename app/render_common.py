"""Shared drawing helpers: fonts, fitting, labels, and the minimal ICCI look."""
import os

from PIL import Image, ImageDraw, ImageFont

from strings import STRINGS

HERE = os.path.dirname(os.path.abspath(__file__))
FONT_DIR = os.path.join(HERE, "fonts")

FAMILIES = {
    "Lato": "Lato-Regular.ttf",
    "Lato-Bold": "Lato-Bold.ttf",
    "Lato-Black": "Lato-Black.ttf",
    "NotoNaskhArabic": "NotoNaskhArabic-Bold.ttf",
    "NotoSansBengali": "NotoSansBengali-Bold.ttf",
}

_TTF_CACHE = {}


def font(family, size):
    key = (family, size)
    cached = _TTF_CACHE.get(key)
    if cached is None:
        path = os.path.join(FONT_DIR, FAMILIES.get(family, FAMILIES["Lato"]))
        try:
            cached = ImageFont.truetype(path, size)
        except OSError:
            cached = ImageFont.load_default()
        _TTF_CACHE[key] = cached
    return cached


def fill(rgb, alpha=255):
    return (rgb[0], rgb[1], rgb[2], alpha) if len(rgb) == 3 else rgb


def digital(delta):
    """HH:MM:SS, the same shape as the app's countdown clock."""
    seconds = max(0, int(delta.total_seconds()))
    return "%02d:%02d:%02d" % (seconds // 3600, (seconds % 3600) // 60, seconds % 60)


def font_for(locale, weight="bold"):
    """Arabic strings need the Naskh face: Lato has no Arabic glyphs."""
    if locale == "arabic":
        return "NotoNaskhArabic"
    return {"black": "Lato-Black", "bold": "Lato-Bold"}.get(weight, "Lato-Regular")


def measure(draw, text, fnt, direction=None):
    if not text:
        return 0, 0
    try:
        l, t, r, b = draw.textbbox((0, 0), text, font=fnt, direction=direction)
        return r - l, b - t
    except Exception:
        return draw.textsize(text, font=fnt)


def fit(draw, text, family, start, minimum, max_width, direction=None):
    size = start
    while size > minimum:
        fnt = font(family, size)
        if measure(draw, text, fnt, direction)[0] <= max_width:
            return fnt
        size -= 4
    return font(family, minimum)


def text(draw, xy, value, fnt, colour, anchor="la", direction=None, spacing=4):
    kwargs = {"font": fnt, "fill": fill(colour), "anchor": anchor}
    if direction:
        kwargs["direction"] = direction
    try:
        draw.text(xy, value, **kwargs)
    except TypeError:                      # very old Pillow without direction
        kwargs.pop("direction", None)
        draw.text(xy, value, **kwargs)


def wrap(draw, value, fnt, max_width, direction=None):
    words, lines, current = value.split(), [], ""
    for word in words:
        candidate = (current + " " + word).strip()
        if measure(draw, candidate, fnt, direction)[0] <= max_width or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def blend(rgb, other, ratio):
    return tuple(int(round(a * (1 - ratio) + b * ratio)) for a, b in zip(rgb, other))


def new_canvas(size, background):
    image = Image.new("RGBA", size, fill(background, 255))
    return image, ImageDraw.Draw(image)


def rule(draw, x0, y, x1, colour, width=3):
    draw.rectangle([x0, y, x1, y + width], fill=fill(colour))


def rounded(draw, box, radius, colour):
    draw.rounded_rectangle(box, radius=radius, fill=fill(colour))


def icon_phone_off(draw, cx, cy, size, colour):
    """Minimal handset + slash, drawn so no icon font is needed."""
    w = max(2, size // 14)
    half = size // 2
    # handset body: two rounded ends and a bar
    draw.rounded_rectangle([cx - half, cy - half // 2, cx + half, cy + half // 2],
                           radius=size // 10, outline=fill(colour), width=w)
    draw.rectangle([cx - half + w * 2, cy - w, cx + half - w * 2, cy + w],
                   fill=fill(colour))
    # slash
    draw.line([cx - half, cy + half, cx + half, cy - half], fill=fill(colour), width=w)


# ---------------------------------------------------------------- screen words

def ui(schedule, key):
    return STRINGS.ui(schedule.locale, key)


def date_line(schedule):
    """e.g. "Saturday, 28 Nov 2026" / "subota, 28 nov 2026" / "السبت، 27 نوفمبر 2026".

    The weekday comes from the locale table, not `strftime`, which is always
    English — that mismatch ("Saturday, 28 stu 2026") is what gave it away.
    Bosnian days and months are lower case; English is capitalised; Arabic has
    no case and uses the Arabic comma.
    """
    locale = schedule.locale
    month_short, _ = STRINGS.gregorian(locale, schedule.now.month)
    day = STRINGS.weekday(locale, schedule.now.weekday())
    if locale == "english":
        day = day.capitalize()
    comma = "،" if locale == "arabic" else ","
    return "%s%s %d %s %d" % (day, comma, schedule.now.day, month_short,
                              schedule.now.year)


def next_label(schedule):
    """NEXT, plus TOMORROW when the prayer being counted down to is tomorrow's."""
    label = ui(schedule, "next")
    prayer = schedule.next_prayer
    if prayer is not None and prayer.prayer_time.date() != schedule.now.date():
        label += " · " + STRINGS.terms(schedule.locale)["tomorrow"].upper()
    return label


def countdown_label(schedule):
    return "%s %s" % (ui(schedule, "in"), digital(schedule.count_down()))


def column_words(schedule):
    """PRAYER / ADHAN / IQAMAH in the screen's language (Latin upper-cased)."""
    terms = STRINGS.terms(schedule.locale)
    return (terms["prayer"].upper(), terms["adhan"].upper(),
            terms["iqamah"].upper())


def header_lines(schedule, settings):
    """The organisation line over the title line.

    With an organisation name the title still needs to be localised — it used to
    stay "Prayer Times" in every language (it is a description, not a brand —
    the corner of the screen says Musalla).
    """
    org = (settings.get("orgName") or "").strip()
    title = ui(schedule, "prayer_times")
    if org:
        return org.upper(), title
    return title.upper(), STRINGS.terms(schedule.locale)["prayer"].title()

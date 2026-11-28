"""Themes and overlay palette.

The 13 ColorThemes are exported from prayer-times-ireland
(`lib/theme/theme.dart`), so the colours are identical. `OverlayPalette` is the
same algorithm as `lib/theme/overlay_palette.dart`: overlays stay light-on-dark
on every theme, with the theme hue preserved.
"""
import colorsys
import json
import os

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")

MIN_CONTRAST = 4.5
MAX_BACKDROP_LUMINANCE = 0.18


def _channel(value):
    value = value / 255.0
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def luminance(rgb):
    r, g, b = rgb
    return 0.2126 * _channel(r) + 0.7152 * _channel(g) + 0.0722 * _channel(b)


def contrast(a, b):
    la, lb = luminance(a), luminance(b)
    light, dark = (la, lb) if la > lb else (lb, la)
    return (light + 0.05) / (dark + 0.05)


def hex_to_rgb(value):
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def rgb_to_hex(rgb):
    return "#%02X%02X%02X" % tuple(max(0, min(255, int(round(c)))) for c in rgb)


def with_lightness(rgb, lightness, saturation):
    r, g, b = (c / 255.0 for c in rgb)
    _, _, _ = r, g, b
    h, _, s = colorsys.rgb_to_hls(r, g, b)
    r2, g2, b2 = colorsys.hls_to_rgb(h, lightness, max(0.0, min(1.0, saturation)))
    return (r2 * 255.0, g2 * 255.0, b2 * 255.0)


class ColorSet:
    def __init__(self, payload):
        self.raw = payload
        self.primary = hex_to_rgb(payload["primary"])
        self.on_primary = hex_to_rgb(payload["onPrimary"])
        self.secondary = hex_to_rgb(payload["secondary"])
        self.on_secondary = hex_to_rgb(payload["onSecondary"])
        self.primary_container = hex_to_rgb(payload["primaryContainer"])
        self.on_primary_container = hex_to_rgb(payload["onPrimaryContainer"])
        self.secondary_container = hex_to_rgb(payload["secondaryContainer"])
        self.on_secondary_container = hex_to_rgb(payload["onSecondaryContainer"])
        self.surface = hex_to_rgb(payload["surface"])
        self.on_surface = hex_to_rgb(payload["onSurface"])


class Theme:
    def __init__(self, payload):
        self.id = payload["id"]
        self.name = payload["name"]
        self.dark = bool(payload["dark"])
        self.colors = ColorSet(payload["colors"])

    def __repr__(self):
        return "<Theme %s%s>" % (self.name, " (dark)" if self.dark else "")


class OverlayPalette:
    """Light-on-dark colours for the countdown and in-progress overlays."""

    def __init__(self, background, foreground, accent):
        self.background = background
        self.foreground = foreground
        self.accent = accent

    @classmethod
    def from_colors(cls, colors):
        primary = colors.primary
        if luminance(primary) <= 0.12:
            background = primary
        else:
            # Same 0.13 lightness as the Flutter OverlayPalette.
            sat = colorsys.rgb_to_hls(*(c / 255.0 for c in primary))[2]
            background = with_lightness(primary, 0.13, min(sat, 0.55))

        foreground = colors.on_primary
        if contrast(background, foreground) < MIN_CONTRAST:
            sat = colorsys.rgb_to_hls(*(c / 255.0 for c in primary))[2]
            foreground = with_lightness(primary, 0.94, min(sat * 0.25, 0.18))
            if contrast(background, foreground) < MIN_CONTRAST:
                foreground = (255.0, 255.0, 255.0)

        sat = colorsys.rgb_to_hls(*(c / 255.0 for c in colors.secondary))[2]
        accent = with_lightness(colors.secondary, 0.82, min(sat, 0.40))
        if contrast(background, accent) < MIN_CONTRAST:
            accent = foreground

        return cls(tuple(int(round(c)) for c in background),
                   tuple(int(round(c)) for c in foreground),
                   tuple(int(round(c)) for c in accent))


class ThemeBook:
    def __init__(self):
        with open(os.path.join(DATA, "themes.json"), encoding="utf-8") as fh:
            payload = json.load(fh)
        self.themes = [Theme(t) for t in payload["themes"]]
        self._by_id = {t.id: t for t in self.themes}

    def by_index(self, index):
        if 0 <= index < len(self.themes):
            return self.themes[index]
        return self.themes[0]

    def for_locale(self, index, locale):
        """Bosnian + the Default theme uses dzemat, exactly like themePod.dart."""
        if locale == "bosnian" and index == 0 and "dzematTheme" in self._by_id:
            return self._by_id["dzematTheme"]
        return self.by_index(index)

    def names(self):
        return [t.name for t in self.themes]


THEMES = ThemeBook()


def blend(a, b, t):
    return tuple(int(round(x * (1 - t) + y * t)) for x, y in zip(a, b))


def _hls(rgb):
    return colorsys.rgb_to_hls(*(c / 255.0 for c in rgb))


def _from_hls(h, l, s):
    r, g, b = colorsys.hls_to_rgb(h % 1.0, max(0.0, min(1.0, l)), max(0.0, min(1.0, s)))
    return (int(round(r * 255)), int(round(g * 255)), int(round(b * 255)))


def ensure_contrast(fg, bg, target, dark_text=None):
    """Darken (or lighten) `fg` along its own hue until it clears `target`.

    A binary search on HSL lightness keeps the colour recognisable instead of
    jumping to black or white, which is what made pale accents (Sunny's sky
    blue, Default's amber) vanish on their backgrounds.
    """
    if contrast(fg, bg) >= target:
        return fg
    if dark_text is None:
        dark_text = luminance(bg) > 0.28
    h, l, s = _hls(fg)
    lo, hi = (0.0, l) if dark_text else (l, 1.0)
    best = (16, 18, 28) if dark_text else (248, 250, 252)
    for _ in range(28):
        mid = (lo + hi) / 2.0
        candidate = _from_hls(h, mid, s)
        if contrast(candidate, bg) >= target:
            best = candidate
            if dark_text:
                lo = mid
            else:
                hi = mid
        else:
            if dark_text:
                hi = mid
            else:
                lo = mid
    if contrast(best, bg) >= target:
        return best
    return (16, 18, 28) if dark_text else (248, 250, 252)


def separate_panel(bg, panel, minimum=1.30, light_text=None):
    """Make the right-hand panel clearly distinct from the canvas.

    Luminance deltas are tiny at the dark end of the scale (Midnight's panel
    and canvas differ by 0.02), so separation is judged by contrast ratio and
    the panel is walked away from the canvas until it clears it.
    """
    if contrast(panel, bg) >= minimum:
        return panel
    if light_text is None:
        light_text = luminance(bg) < 0.5
    # Move the panel away from the text, not just away from the canvas:
    # lightening a mid-blue panel leaves white text short of 7:1.
    choices = [(0, 0, 0)] if light_text else [(255, 255, 255), (0, 0, 0)]
    for towards in choices:
        for step in (0.06, 0.12, 0.18, 0.24, 0.30, 0.38, 0.46, 0.55, 0.64):
            candidate = blend(panel, towards, step)
            if contrast(candidate, bg) >= minimum:
                return candidate
    return blend(panel, choices[-1], 0.6)


def cap_luminance(rgb, maximum=0.80):
    """Keep a bright hue (Sunny's yellow) below the eye-burn line."""
    if luminance(rgb) <= maximum:
        return rgb
    h, l, s = _hls(rgb)
    while l > 0.05:
        l -= 0.01
        candidate = _from_hls(h, l, s)
        if luminance(candidate) <= maximum:
            return candidate
    return rgb


def fit_pair(fg, bg, target, dark_text):
    """Move `bg`'s lightness away from `fg` until the pair reaches `target`."""
    if contrast(fg, bg) >= target:
        return bg
    h, l, s = _hls(bg)
    for _ in range(24):
        l = min(1.0, l + 0.03) if dark_text else max(0.0, l - 0.03)
        candidate = _from_hls(h, l, s)
        if contrast(fg, candidate) >= target or l in (0.0, 1.0):
            return candidate
    return bg


class ScreenPalette:
    """Colours for the timetable itself, one set per theme.

    The Flutter app hid its surface behind `primary`/`primaryContainer` at
    partial alpha and gave accent text a dark stroke outline. Drawing flat text
    on the raw surface lost both: seven themes became white, Default/Olive/
    Dzemat shared a beige, the dark themes went pure black, and accent text sat
    at 1.1-1.8:1. This rebuilds the layered look and then enforces contrast.
    """

    def __init__(self, bg, panel, fg, panel_fg, muted, panel_muted, accent_bar,
                 accent_text, highlight_bg, highlight_border, highlight_fg,
                 highlight_muted, rule, panel_rule):
        self.bg = bg
        self.panel = panel
        self.fg = fg
        self.panel_fg = panel_fg
        self.muted = muted
        self.panel_muted = panel_muted
        self.accent_bar = accent_bar
        self.accent_text = accent_text
        self.highlight_bg = highlight_bg
        self.highlight_border = highlight_border
        self.highlight_fg = highlight_fg
        self.highlight_muted = highlight_muted
        self.rule = rule
        self.panel_rule = panel_rule

    @classmethod
    def from_theme(cls, theme):
        c = theme.colors
        if theme.dark:
            bg = c.primary
            panel = (c.primary_container
                     if luminance(c.primary_container) > luminance(bg)
                     else blend(bg, (255, 255, 255), 0.08))

            seed = c.on_primary if luminance(c.on_primary) > luminance(c.on_surface) \
                else c.on_surface
            fg = ensure_contrast(seed, bg, 9.0, dark_text=False)

            panel = separate_panel(bg, panel, light_text=True)
            panel_fg = ensure_contrast(fg, panel, 7.5, dark_text=False)
            panel = fit_pair(panel_fg, panel, 7.5, dark_text=False)
            panel = separate_panel(bg, panel, light_text=True)
            panel_fg = ensure_contrast(panel_fg, panel, 7.5, dark_text=False)

            muted = ensure_contrast(blend(fg, bg, 0.28), bg, 5.2, dark_text=False)
            panel_muted = ensure_contrast(muted, panel, 4.8, dark_text=False)

            sh, sl, ss = _hls(c.secondary)
            accent_bar = ensure_contrast(_from_hls(sh, max(sl, 0.62), max(ss, 0.55)),
                                         bg, 3.5, dark_text=False)
            accent_text = ensure_contrast(accent_bar, panel, 4.8, dark_text=False)
            accent_text = ensure_contrast(accent_text, bg, 5.0, dark_text=False)

            highlight_bg = blend(panel, accent_bar, 0.22)
            highlight_fg = ensure_contrast(accent_text, highlight_bg, 5.5,
                                           dark_text=False)
            highlight_bg = fit_pair(highlight_fg, highlight_bg, 5.5, dark_text=False)
            highlight_border = ensure_contrast(accent_bar, highlight_bg, 2.4,
                                               dark_text=False)
            highlight_muted = ensure_contrast(blend(highlight_fg, highlight_bg, 0.22),
                                              highlight_bg, 4.8, dark_text=False)
            rule = blend(fg, bg, 0.72)
            panel_rule = blend(panel_fg, panel, 0.72)
        else:
            raw = blend(c.primary_container, c.primary, 0.35)
            h, l, s = _hls(raw)
            bg = _from_hls(h, min(max(l, 0.74), 0.85), max(s, 0.28) if s > 0.08 else s)
            bg = cap_luminance(bg)

            bh, bl, bs = _hls(bg)
            panel = _from_hls(bh, min(0.93, bl + 0.08), max(0.10, bs * 0.75))
            panel = separate_panel(bg, panel, light_text=False)

            fg = ensure_contrast(c.on_surface, bg, 8.0, dark_text=True)
            panel_fg = ensure_contrast(fg, panel, 8.0, dark_text=True)

            muted = ensure_contrast(blend(fg, bg, 0.30), bg, 5.0, dark_text=True)
            panel_muted = ensure_contrast(muted, panel, 4.8, dark_text=True)

            sh, sl, ss = _hls(c.secondary)
            accent_bar = ensure_contrast(_from_hls(sh, min(sl, 0.46), max(ss, 0.58)),
                                         panel, 3.2, dark_text=True)
            accent_bar = ensure_contrast(accent_bar, bg, 3.0, dark_text=True)
            accent_text = ensure_contrast(
                _from_hls(sh, min(sl, 0.36), max(ss, 0.68)), panel, 5.0, dark_text=True)
            accent_text = ensure_contrast(accent_text, bg, 4.8, dark_text=True)

            hseed = blend(c.secondary_container, c.secondary, 0.28)
            hh, hl, hs = _hls(hseed)
            highlight_bg = _from_hls(hh, min(max(hl, 0.78), 0.88), max(hs, 0.45))
            highlight_fg = ensure_contrast(accent_text, highlight_bg, 5.5,
                                           dark_text=True)
            highlight_bg = fit_pair(highlight_fg, highlight_bg, 5.5, dark_text=True)
            highlight_border = ensure_contrast(accent_bar, highlight_bg, 2.2,
                                               dark_text=True)
            highlight_muted = ensure_contrast(blend(highlight_fg, highlight_bg, 0.20),
                                              highlight_bg, 4.8, dark_text=True)
            rule = blend(fg, bg, 0.72)
            panel_rule = blend(panel_fg, panel, 0.72)

        return cls(bg, panel, fg, panel_fg, muted, panel_muted, accent_bar,
                   accent_text, highlight_bg, highlight_border, highlight_fg,
                   highlight_muted, rule, panel_rule)

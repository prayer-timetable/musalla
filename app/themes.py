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

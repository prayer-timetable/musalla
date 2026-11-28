#!/usr/bin/env python3
"""Audit every theme's screen palette.

Fails if any theme would be hard to read on a hall screen:

  * a white or near-white canvas (the Flutter surface leak), or two themes
    sharing a background colour,
  * text below AAA (7:1) against the canvas or the landscape panel,
  * muted labels below 4.5:1,
  * an accent (NEXT label, countdown) below 4.5:1,
  * a highlighted next-prayer row whose text is below 5:1,
  * a landscape panel that does not separate from the canvas (1.25:1).

  python3 tools/verify_themes.py
  python3 tools/verify_themes.py --json
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))

import themes  # noqa: E402

MIN_TEXT = 7.0          # WCAG AAA for body text
MIN_MUTED = 4.5         # AA for secondary labels
MIN_ACCENT = 4.5
MIN_HIGHLIGHT = 5.0
MIN_PANEL_SEPARATION = 1.25
MAX_BACKGROUND_LUMINANCE = 0.80


def audit():
    rows = []
    problems = []
    backgrounds = {}

    for index, theme in enumerate(themes.THEMES.themes):
        name = theme.name
        p = themes.ScreenPalette.from_theme(theme)
        bg_hex = themes.rgb_to_hex(p.bg)
        backgrounds.setdefault(bg_hex, []).append(name)

        checks = [
            ("fg/bg", themes.contrast(p.fg, p.bg), MIN_TEXT),
            ("fg/panel", themes.contrast(p.panel_fg, p.panel), MIN_TEXT),
            ("muted/bg", themes.contrast(p.muted, p.bg), MIN_MUTED),
            ("muted/panel", themes.contrast(p.panel_muted, p.panel), MIN_MUTED),
            ("accent/bg", themes.contrast(p.accent_text, p.bg), MIN_ACCENT),
            ("accent/panel", themes.contrast(p.accent_text, p.panel), MIN_ACCENT),
            ("highlight", themes.contrast(p.highlight_fg, p.highlight_bg), MIN_HIGHLIGHT),
            ("highlight muted", themes.contrast(p.highlight_muted, p.highlight_bg), MIN_MUTED),
            ("panel separation", themes.contrast(p.panel, p.bg), MIN_PANEL_SEPARATION),
        ]

        row = {
            "index": index,
            "theme": name,
            "dark": theme.dark,
            "bg": bg_hex,
            "panel": themes.rgb_to_hex(p.panel),
            "fg": themes.rgb_to_hex(p.fg),
            "accent": themes.rgb_to_hex(p.accent_text),
            "highlight": themes.rgb_to_hex(p.highlight_bg),
            "checks": {label: round(value, 2) for label, value, _ in checks},
        }
        rows.append(row)

        if themes.luminance(p.bg) > MAX_BACKGROUND_LUMINANCE:
            problems.append("%s: canvas %s is too bright (%.2f)"
                            % (name, bg_hex, themes.luminance(p.bg)))
        for label, value, minimum in checks:
            if value < minimum:
                problems.append("%s: %s %.2f < %.2f" % (name, label, value, minimum))

    for bg_hex, names in backgrounds.items():
        if len(names) > 1:
            problems.append("shared background %s: %s" % (bg_hex, ", ".join(names)))
    return rows, problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    rows, problems = audit()
    if args.json:
        print(json.dumps({"themes": rows, "problems": problems}, indent=2))
        return 1 if problems else 0

    print("%-3s %-9s %-4s %-9s %-9s %s"
          % ("#", "theme", "mode", "canvas", "panel", "contrast (text/muted/accent/highlight)"))
    for row in rows:
        c = row["checks"]
        print("%-3d %-9s %-4s %-9s %-9s fg %.1f | muted %.1f | accent %.1f | row %.1f"
              % (row["index"], row["theme"], "dark" if row["dark"] else "light",
                 row["bg"], row["panel"], c["fg/bg"], c["muted/bg"],
                 c["accent/bg"], c["highlight"]))

    if problems:
        print("\nFAIL (%d)" % len(problems))
        for problem in problems:
            print("  - %s" % problem)
        return 1
    print("\nOK: %d themes, %d distinct canvases, every pair clears its target"
          % (len(rows), len(backgrounds := {r["bg"] for r in rows})))
    return 0


if __name__ == "__main__":
    sys.exit(main())

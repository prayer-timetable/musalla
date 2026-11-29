#!/usr/bin/env python3
"""Check the screen speaks the selected language, and that it can draw it.

    python3 tools/verify_i18n.py

Two failure modes this covers, both seen for real:

* English left on a Bosnian/Arabic screen — the title stayed "Prayer Times",
  the date used `strftime("%A")` ("Saturday, 28 stu 2026"), and NEXT / IN were
  hardcoded.
* Words that translate fine but cannot be drawn: the bundled Lato was a subset
  with no `č`, so "početi" came out as "po□eti", and Arabic strings drawn in
  Lato were boxes until the locale font was used.

The second check walks every string the screen can print, with the font that
actually draws it, against the font's cmap.
"""
import ast
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, "..", "app")
sys.path.insert(0, APP)

from datetime import datetime  # noqa: E402

import render_common  # noqa: E402
from config import DEFAULT_SETTINGS  # noqa: E402
from engine import Schedule  # noqa: E402
from fontTools.ttLib import TTFont  # noqa: E402
from strings import STRINGS  # noqa: E402

LOCALES = ("english", "bosnian", "arabic")
FONTS = {name: TTFont(os.path.join(APP, "fonts", name + ".ttf")).getBestCmap()
         for name in ("Lato-Regular", "Lato-Bold", "Lato-Black",
                      "NotoNaskhArabic-Bold", "NotoSansBengali-Bold")}

# Characters that are punctuation or digits, not language.
SKIP = set(" ·@.,،:؛-_/()[]0123456789%+")

FAILURES = []


def check(label, ok, detail=""):
    print("%-56s %s%s" % (label, "OK" if ok else "FAIL",
                          ("   " + detail) if detail else ""))
    if not ok:
        FAILURES.append(label)


def font_for_line(line, locale):
    family = line.get("fontFamily") or "Lato"
    if family == "NotoNaskhArabic":
        return "NotoNaskhArabic-Bold"
    if family == "NotoSansBengali":
        return "NotoSansBengali-Bold"
    return "Lato-Black"


def missing(text, font):
    return "".join(sorted({ch for ch in text
                           if ch not in SKIP and ord(ch) not in FONTS[font]}))


def schedule_at(locale, when):
    return Schedule(when, DEFAULT_SETTINGS, "dublin", locale, STRINGS, {})


def main():
    # ---------------------------------------------------- every string is drawable
    for locale in LOCALES:
        # The screen draws its own words in the locale's face: Noto Naskh for
        # Arabic, Lato otherwise. Anything else is how tofu boxes happen.
        mine = "NotoNaskhArabic-Bold" if locale == "arabic" else "Lato-Black"
        texts = [(STRINGS.ui(locale, key), mine)
                 for key in ("prayer_times", "next", "in", "no_data")]
        texts += [(value, mine) for value in STRINGS.terms(locale).values()
                  if isinstance(value, str)]
        texts += [(name, mine) for name in STRINGS.prayer_names(locale)]
        texts += [(name, mine) for name in
                  (STRINGS.weekday(locale, day) for day in range(7))]
        texts += [(name, mine) for name in STRINGS.gregorian(locale, 11)]
        for key in ("countdown", "mobileOff"):
            for line in STRINGS.overlay.get(key) or []:
                texts.append((line.get("text", ""), font_for_line(line, locale)))

        gaps = {}
        for text, font in texts:
            lost = missing(text, font)
            if lost:
                gaps.setdefault(font, set()).update(lost)
        check("%s: every string has its glyphs" % locale, not gaps,
              "; ".join("%s lacks %s" % (font, "".join(sorted(chars)))
                        for font, chars in gaps.items()))

    # ------------------------------------------------------- the labels themselves
    after_isha = datetime(2026, 11, 27, 20, 15)
    before = datetime(2026, 11, 27, 15, 10)

    expected = {
        "english": {
            "weekday": "Friday", "title": "Prayer Times", "next": "NEXT",
            "in": "IN", "tomorrow": "TOMORROW", "columns": ("PRAYER", "ADHAN", "IQAMAH"),
        },
        "bosnian": {
            "weekday": "petak", "title": "Vremena namaza", "next": "SLJEDEĆI",
            "in": "ZA", "tomorrow": "SUTRA", "columns": ("NAMAZ", "EZAN", "IKAMET"),
        },
        "arabic": {
            "weekday": "الجمعة", "title": "أوقات الصلاة", "next": "التالي",
            "in": "بعد", "tomorrow": "غداً", "columns": ("صلاة", "أذان", "إقامة"),
        },
    }

    for locale, want in expected.items():
        schedule = schedule_at(locale, before)
        line = render_common.date_line(schedule)
        check("%s: the date is in the language" % locale, want["weekday"] in line,
              line)

        top, title = render_common.header_lines(schedule, {"orgName": "Masjid"})
        check("%s: the title is translated" % locale, title == want["title"], title)

        label = render_common.next_label(schedule)
        check("%s: NEXT is translated" % locale, label == want["next"], label)

        count = render_common.countdown_label(schedule)
        check("%s: IN is translated" % locale,
              count.startswith(want["in"] + " "), count)

        check("%s: table headers are translated" % locale,
              render_common.column_words(schedule) == want["columns"],
              str(render_common.column_words(schedule)))

        # After the last prayer the NEXT label carries the word for tomorrow.
        late = schedule_at(locale, after_isha)
        label = render_common.next_label(late)
        check("%s: TOMORROW is translated" % locale,
              label.endswith(want["tomorrow"]), label)

    # --------------------------------------------- no English left in the renderers
    # Look at the string literals the module can actually draw, not comments or
    # docstrings. The product line in the corner ("Musalla") is not a word the
    # screen translates.
    banned = {"NEXT", "NEXT · TOMORROW", "PRAYER", "ADHAN", "IQAMAH",
              "PRAYER TIMES", "Prayer Times", "No timetable data", "IN"}
    offenders = []
    for name in ("render_portrait.py", "render_landscape.py", "render_overlays.py"):
        with open(os.path.join(APP, name), encoding="utf-8") as fh:
            tree = ast.parse(fh.read(), filename=name)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                value = node.value
                if value in banned or value.startswith("IN "):
                    offenders.append("%s:%d %r" % (name, node.lineno, value))
    check("no hardcoded English in the renderers", not offenders,
          "; ".join(offenders))

    print()
    if FAILURES:
        print("FAIL: %d case(s)" % len(FAILURES))
        return 1
    print("OK: the screen is translated and can draw every word")
    return 0


if __name__ == "__main__":
    sys.exit(main())

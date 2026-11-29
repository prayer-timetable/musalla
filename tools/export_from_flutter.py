#!/usr/bin/env python3
"""Export prayer-times-ireland data into musalla's JSON files.

Everything the display needs is generated from the Flutter sources so the
Python edition can never drift from the app:

  data/cities.json     28 normal + 28 leap city maps
  data/themes.json     the 13 ColorThemes (plus dzemat for Bosnian)
  data/hijri.json      the Umm al-Qura lunar table
  data/strings.json    EN/AR/BS terms, prayer names and overlay lines

Usage:
  python3 tools/export_from_flutter.py \
      --app ../prayer-times-ireland \
      --hijri ~/.pub-cache/git/hijri_date-*/lib

Re-run it whenever a city, theme or translation changes upstream.
"""
import argparse
import glob
import json
import os
import re
import sys

CITIES = [
    "athlone", "ballina", "ballinasloe", "ballyhaunis", "carlow", "castlebar",
    "cavan", "clonmel", "cork", "drogheda", "dublin", "dundalk", "ennis",
    "galway", "kilkenny", "letterkenny", "limerick", "longford", "monaghan",
    "mullingar", "navan", "portlaoise", "roscommon", "sligo", "tralee",
    "tullamore", "waterford", "wexford",
]
CITY_NAMES = [c.capitalize() for c in CITIES]


# --------------------------------------------------------------------- cities

def parse_city(text):
    """Dart `{'1': {'1': [[6,43],...]}}` -> {'1': {'1': [[6,43],...]}}."""
    months = {}
    month_starts = [(int(m.group(1)), m.start(), m.end())
                    for m in re.finditer(r"'(\d{1,2})':\s*\{", text)
                    if 1 <= int(m.group(1)) <= 12]
    for idx, (month, _start, body_start) in enumerate(month_starts):
        end = month_starts[idx + 1][1] if idx + 1 < len(month_starts) else len(text)
        body = text[body_start:end]
        days = {}
        for d in re.finditer(r"'(\d{1,2})':\s*\[((?:\[\s*\d+\s*,\s*\d+\s*\]\s*,?\s*)+)\]", body):
            pairs = re.findall(r"\[\s*(\d+)\s*,\s*(\d+)\s*\]", d.group(2))
            days[d.group(1)] = [[int(h), int(m)] for h, m in pairs]
        if days:
            months[str(month)] = days
    return months


def export_cities(app):
    out = {"cities": [], "normal": {}, "leap": {}}
    for name, human in zip(CITIES, CITY_NAMES):
        entry = {"id": name, "name": human}
        for variant, folder in (("normal", "cities"), ("leap", "cities-leap")):
            path = os.path.join(app, "lib", "store", "res", folder, name + ".dart")
            if not os.path.exists(path):
                raise SystemExit("missing %s" % path)
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            table = parse_city(text)
            if len(table) != 12:
                raise SystemExit("%s: parsed %d months, expected 12" % (path, len(table)))
            out[variant][name] = table
            entry[variant + "_months"] = len(table)
            entry[variant + "_days"] = sum(len(v) for v in table.values())
        out["cities"].append(entry)
    return out


# --------------------------------------------------------------------- themes

COLOUR_KEYS = [
    "primary", "onPrimary", "secondary", "onSecondary",
    "primaryContainer", "onPrimaryContainer",
    "secondaryContainer", "onSecondaryContainer", "surface", "onSurface",
]


def export_themes(app):
    path = os.path.join(app, "lib", "theme", "theme.dart")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()

    themes = []
    for m in re.finditer(r"ColorTheme\s+(\w+)\s*=\s*ColorTheme\((.*?)\n\);", text, re.S):
        var, body = m.group(1), m.group(2)
        name = re.search(r"name:\s*'([^']*)'", body)
        dark = re.search(r"dark:\s*(true|false)", body)
        colours = {}
        for key in COLOUR_KEYS:
            c = re.search(r"\b%s:\s*(?:const\s+)?Color\((0x[0-9A-Fa-f]{8})\)" % key, body)
            if not c:
                c = re.search(r"\b%s:\s*const\s+Color\.fromARGB\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)" % key, body)
                if not c:
                    raise SystemExit("%s: no colour for %s" % (var, key))
                a, r, g, b = (int(x) for x in c.groups())
                colours[key] = "#%02X%02X%02X" % (r, g, b)
                continue
            argb = int(c.group(1), 16)
            colours[key] = "#%02X%02X%02X" % ((argb >> 16) & 0xFF, (argb >> 8) & 0xFF, argb & 0xFF)
        themes.append({
            "id": var,
            # dzematTheme is exported as "Default" upstream; name it after the
            # palette so the admin pickers show 13 distinct themes.
            "name": "Dzemat" if var == "dzematTheme"
                    else (name.group(1) if name else var),
            "dark": (dark.group(1) == "true") if dark else False,
            "colors": colours,
        })
    if not themes:
        raise SystemExit("no themes parsed")

    order = re.search(r"List<ColorTheme>\s+themes\s*=\s*\[(.*?)\]", text, re.S)
    if order:
        ids = [x.strip() for x in order.group(1).split(",") if x.strip()]
        ranked = sorted(themes, key=lambda t: ids.index(t["id"]) if t["id"] in ids else 99)
    else:
        ranked = themes
    return {"themes": ranked}


# ---------------------------------------------------------------------- hijri

def export_hijri(path):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    m = re.search(r"ummAlquraDateArray\s*=\s*\[(.*?)\];", text, re.S)
    if not m:
        raise SystemExit("no ummAlquraDateArray in %s" % path)
    values = [int(x) for x in re.findall(r"\d+", m.group(1))]
    return {"ummAlquraDateArray": values}


# ------------------------------------------------------------------ strings

def _unquote(s):
    return s.replace("\\'", "'").replace('\\"', '"')


def _block(text, start_pattern):
    m = re.search(start_pattern, text, re.S)
    if not m:
        raise SystemExit("block not found: %s" % start_pattern)
    depth, i = 1, m.end()
    while i < len(text) and depth:
        if text[i] == "(":
            depth += 1
        elif text[i] == ")":
            depth -= 1
        i += 1
    return text[m.end():i - 1]


def export_strings(app):
    path = os.path.join(app, "lib", "store", "box", "translations.dart")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()

    out = {"translations": {}}
    for var, key in (("englishTranslation", "english"),
                     ("bosnianTranslation", "bosnian"),
                     ("arabicTranslation", "arabic")):
        body = _block(text, r"%s\s*=\s*Translation\(" % var)
        name = re.search(r"name:\s*'([^']*)'", body)
        names = re.search(r"prayerNames:\s*\[(.*?)\]", body, re.S)
        terms_body = _block(body, r"terms:\s*TTerms\(")
        terms = {}
        for tm in re.finditer(r"(\w+):\s*'((?:[^'\\]|\\.)*)'", terms_body):
            terms[tm.group(1)] = _unquote(tm.group(2))
        out["translations"][key] = {
            "name": name.group(1) if name else key,
            "prayerNames": [_unquote(x.strip().strip("'"))
                            for x in (names.group(1).split(",") if names else [])
                            if x.strip()],
            "terms": terms,
        }

    # Overlay line sets (structure changed in 0.4.4/0.4.5, so parse defensively).
    def lines(const_name):
        found = []
        m = re.search(r"%s\s*=\s*\[(.*?)\n\];" % const_name, text, re.S)
        if not m:
            return found
        for item in re.finditer(
                r"text:\s*'((?:[^'\\]|\\.)*)'.*?fontFamily:\s*'([^']*)'.*?direction:\s*TextDirection\.(\w+)",
                m.group(1), re.S):
            found.append({
                "text": _unquote(item.group(1)),
                "fontFamily": item.group(2),
                "direction": "rtl" if item.group(3) == "rtl" else "ltr",
            })
        return found

    out["overlay"] = {
        "countdown": lines("prayerBeginOverlayLines"),
        "mobileOff": lines("mobileOffOverlayLines"),
        "urduPrayerNames": _list_const(text, "_urduPrayerNames"),
        "bengaliPrayerNames": _list_const(text, "_bengaliPrayerNames"),
    }
    out["hijriNames"] = export_hijri_names(app)
    return out


def _list_const(text, name):
    m = re.search(r"const\s+%s\s*=\s*\[(.*?)\];" % name, text, re.S)
    if not m:
        return []
    return [_unquote(x.strip().strip("'")) for x in m.group(1).split(",") if x.strip()]


def export_hijri_names(app):
    """Month/weekday names for en/ar/bs from the hijri package."""
    path = glob.glob(os.path.expanduser(
        "~/.pub-cache/git/hijri_date-*/lib/hijri_array.dart"))
    if not path:
        return {}
    with open(path[0], encoding="utf-8") as fh:
        text = fh.read()
    wanted = {
        "en": ("monthNames", "monthShortNames", "wdNames", "shortWdNames"),
        "ar": ("arMonthNames", "arMonthShortNames", "arWkNames", "arShortWdNames"),
        "bs": ("bsMonthNames", "bsMonthShortNames", "bsWdNames", "bsShortWdNames"),
    }
    out = {}
    for locale, names in wanted.items():
        out[locale] = {}
        for const in names:
            m = re.search(r"const\s+Map<int,\s*String>\s+%s\s*=\s*\{(.*?)\};" % const, text, re.S)
            if not m:
                continue
            pairs = re.findall(r"(\d+):\s*'((?:[^'\\]|\\.)*)'", m.group(1))
            out[locale][const] = {k: _unquote(v) for k, v in pairs}
    return out


# ---------------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True, help="path to prayer-times-ireland")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "..", "data"))
    args = ap.parse_args()

    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)

    cities = export_cities(args.app)
    themes = export_themes(args.app)
    strings = export_strings(args.app)

    hijri_path = glob.glob(os.path.expanduser(
        "~/.pub-cache/git/hijri_date-*/lib/hijri_array.dart"))
    if not hijri_path:
        raise SystemExit("hijri_date not in the pub cache; run flutter pub get first")
    hijri = export_hijri(hijri_path[0])

    for name, payload in (("cities", cities), ("themes", themes),
                          ("strings", strings), ("hijri", hijri)):
        path = os.path.join(out, name + ".json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, separators=(",", ":"))
        print("%-8s %7.1f KB  %s" % (name, os.path.getsize(path) / 1024.0, path))

    print("\ncities %d, themes %d, translations %s, lunar entries %d" % (
        len(cities["cities"]), len(themes["themes"]),
        ",".join(sorted(strings["translations"])), len(hijri["ummAlquraDateArray"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())

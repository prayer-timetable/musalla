#!/usr/bin/env python3
"""Prove musalla's engine matches prayer_timetable (the library the app uses).

Builds a matrix of cities × dates × settings, runs the Dart reference through
`tools/parity/`, runs musalla's engine on the same inputs, and diffs the results.

  python3 tools/verify_parity.py              # full matrix
  python3 tools/verify_parity.py --quick      # 3 cities, 4 dates
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, "..", "app")
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, APP)

from engine import build_day  # noqa: E402
from strings import STRINGS  # noqa: E402

CITIES = json.load(open(os.path.join(ROOT, "data", "cities.json"), encoding="utf-8"))

SETTINGS = {
    "plain": {
        "jamaahPerPrayer": [False] * 6,
        "jamaahMethods": ["afterthis", "", "afterthis", "afterthis", "afterthis", "afterthis"],
        "jamaahOffsets": [[0, 5], [0, 0], [0, 5], [0, 5], [0, 5], [0, 5]],
        "joinMaghrib": False, "joinDhuhr": False, "hijriOffset": 0,
    },
    "jamaah": {
        "jamaahPerPrayer": [True, False, True, True, True, True],
        "jamaahMethods": ["fixed", "", "afterthis", "afterthis", "afterthis", "fixed"],
        "jamaahOffsets": [[6, 30], [0, 0], [0, 15], [0, 10], [0, 5], [21, 0]],
        "joinMaghrib": False, "joinDhuhr": False, "hijriOffset": 0,
    },
    "joined": {
        "jamaahPerPrayer": [True, False, True, True, True, True],
        "jamaahMethods": ["afterthis", "", "afterthis", "afterthis", "afterthis", "afterthis"],
        "jamaahOffsets": [[0, 15], [0, 0], [0, 10], [0, 10], [0, 5], [0, 10]],
        "joinMaghrib": True, "joinDhuhr": True, "hijriOffset": 0,
    },
    "hijri_plus1": {
        "jamaahPerPrayer": [True, False, True, True, True, True],
        "jamaahMethods": ["afterthis", "", "afterthis", "afterthis", "afterthis", "afterthis"],
        "jamaahOffsets": [[0, 15], [0, 0], [0, 10], [0, 10], [0, 5], [0, 10]],
        "joinMaghrib": False, "joinDhuhr": False, "hijriOffset": 1,
    },
}

# DST boundaries, a leap day, a Friday, both solstices.
DATES = [
    (2026, 1, 15),
    (2026, 3, 29),      # spring forward
    (2026, 6, 21),
    (2026, 10, 25),     # fall back
    (2026, 11, 27),     # Friday
    (2024, 2, 29),      # leap day
    (2024, 12, 21),
    (2027, 7, 1),
]


def build_cases(cities, dates, settings_names, quick=False):
    cases = []
    for city in cities:
        for year, month, day in dates:
            for label, settings in settings_names.items():
                cases.append({
                    "city": city, "year": year, "month": month, "day": day,
                    "settings": settings, "label": label,
                })
    if quick:
        cases = [c for c in cases if c["city"] in ("dublin", "letterkenny", "cork")]
    return cases


def dart_results(cases):
    workdir = os.path.join(HERE, "parity")
    subprocess.run(["dart", "pub", "get"], cwd=workdir, check=True,
                   stdout=subprocess.DEVNULL)
    cities = os.path.join(ROOT, "data", "cities.json")
    handle, cases_path = tempfile.mkstemp(suffix=".json")
    with os.fdopen(handle, "w", encoding="utf-8") as fh:
        json.dump([{k: v for k, v in c.items() if k != "label"} for c in cases], fh)
    try:
        output = subprocess.run(
            ["dart", "run", "bin/parity.dart", cities, cases_path],
            cwd=workdir, check=True, capture_output=True, text=True).stdout
    finally:
        os.unlink(cases_path)
    return json.loads(output.strip().splitlines()[-1])


def python_results(cases):
    out = []
    names = STRINGS.prayer_names("english")
    for case in cases:
        day = datetime(case["year"], case["month"], case["day"])
        prayers = build_day(day, case["settings"], case["city"], names)
        out.append({
            "city": case["city"], "year": case["year"],
            "month": case["month"], "day": case["day"],
            "prayers": [
                {
                    "name": p.name,
                    "adhan": p.prayer_time.strftime("%H:%M"),
                    "iqamah": None if p.jamaah_time == p.prayer_time
                    else p.jamaah_time.strftime("%H:%M"),
                }
                for p in prayers
            ],
        })
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--city", action="append")
    args = ap.parse_args()

    cities = args.city or [c["id"] for c in CITIES["cities"]]
    cases = build_cases(cities, DATES, SETTINGS, quick=args.quick)
    print("cases       %d (%d cities x %d dates x %d settings)"
          % (len(cases), len(cities), len(DATES), len(SETTINGS)))

    dart = dart_results(cases)
    python = python_results(cases)

    failures = 0
    for reference, mine, case in zip(dart, python, cases):
        for expected, actual in zip(reference["prayers"], mine["prayers"]):
            for field in ("adhan", "iqamah"):
                if expected[field] != actual[field]:
                    failures += 1
                    if failures <= 15:
                        print("MISMATCH %s %04d-%02d-%02d %-9s %-8s %s: dart %s musalla %s"
                              % (case["city"], case["year"], case["month"], case["day"],
                                 case["label"], expected["name"], field,
                                 expected[field], actual[field]))
    total = sum(len(r["prayers"]) * 2 for r in dart)
    if failures:
        print("\nFAIL: %d of %d times differ" % (failures, total))
        return 1
    print("OK: %d times identical across %d cases" % (total, len(cases)))
    return 0


if __name__ == "__main__":
    sys.exit(main())

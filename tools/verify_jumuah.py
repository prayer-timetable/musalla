#!/usr/bin/env python3
"""Check the Friday row names: one sitting is "Jummuah", two are "1" and "2".

   python3 tools/verify_jumuah.py
"""
import os
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))

import engine  # noqa: E402
import strings  # noqa: E402

BASE = {
    "jamaahPerPrayer": [True, False, True, True, True, True],
    "jamaahMethods": ["afterthis", "", "afterthis", "afterthis", "afterthis", "afterthis"],
    "jamaahOffsets": [[0, 15], [0, 0], [0, 10], [0, 10], [0, 5], [0, 10]],
    "joinMaghrib": False, "joinDhuhr": False, "hijriOffset": 0,
    "jummuahMinutes": 45,
}

CASES = [
    ("one sitting", dict(jummuah1Enabled=True, jummuah2Enabled=False,
                         jummuahTime=[13, 15], jummuahTime2=[14, 0]), ["Jummuah"]),
    ("second only", dict(jummuah1Enabled=False, jummuah2Enabled=True,
                         jummuahTime=[13, 15], jummuahTime2=[14, 0]), ["Jummuah"]),
    ("both, same time", dict(jummuah1Enabled=True, jummuah2Enabled=True,
                             jummuahTime=[13, 15], jummuahTime2=[13, 15]), ["Jummuah"]),
    ("both, different times", dict(jummuah1Enabled=True, jummuah2Enabled=True,
                                   jummuahTime=[13, 15], jummuahTime2=[14, 0]),
     ["Jummuah 1", "Jummuah 2"]),
    ("no sitting", dict(jummuah1Enabled=False, jummuah2Enabled=False,
                        jummuahTime=[13, 15], jummuahTime2=[14, 0]), []),
]

FRIDAY = datetime(2026, 11, 27, 11, 0)


def main():
    failures = 0
    for label, overrides, expected in CASES:
        settings = dict(BASE, **overrides)
        schedule = engine.Schedule(FRIDAY, settings, "dublin", "english",
                                   strings.STRINGS, {})
        names = [p.name for p in schedule.today_displayed if p.is_jummuah]
        ok = names == expected
        failures += 0 if ok else 1
        print("%-22s %-8s %s" % (label, "OK" if ok else "FAIL", names or "(Dhuhr kept)"))

    # The same rule must hold inside the in-progress overlay window.
    settings = dict(BASE, jummuah1Enabled=True, jummuah2Enabled=True,
                    jummuahTime=[13, 15], jummuahTime2=[13, 15])
    schedule = engine.Schedule(datetime(2026, 11, 27, 13, 20), settings,
                               "dublin", "english", strings.STRINGS, {})
    overlay = schedule.overlay
    ok = overlay is not None and overlay.name == "Jummuah"
    failures += 0 if ok else 1
    print("%-22s %-8s %s" % ("duplicate times overlay", "OK" if ok else "FAIL",
                             overlay.name if overlay else None))

    print("\n%s" % ("OK: Friday naming rule holds" if not failures
                    else "FAIL: %d case(s)" % failures))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

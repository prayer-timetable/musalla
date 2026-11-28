"""Umm al-Qura Hijri conversion.

A direct port of prayer-timetable/hijri_date (`hijri_calendar.dart` +
`hijri_array.dart`), which is the fork prayer-times-ireland uses, so a date
shows the same Hijri day in both apps — including the same 1356–1500 AH range.
"""
import json
import math
import os

from strings import STRINGS, eastern

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")

with open(os.path.join(DATA, "hijri.json"), encoding="utf-8") as _fh:
    ARRAY = json.load(_fh)["ummAlquraDateArray"]


def _index(i):
    if i < 0 or i >= len(ARRAY):
        raise ValueError("Hijri date outside 1356-1500 AH")
    return ARRAY[i]


def _gmod(n, m):
    return ((n % m) + m) % m


class HijriDate:
    def __init__(self, year, month, day, week_day=0, length_of_month=0):
        self.year = year
        self.month = month
        self.day = day
        self.week_day = week_day
        self.length_of_month = length_of_month

    def __repr__(self):
        return "<Hijri %04d-%02d-%02d>" % (self.year, self.month, self.day)


def from_gregorian(year, month, day):
    """Gregorian -> Hijri, mirroring `HijriCalendar.gregorianToHijri`."""
    y, m, d = year, month, day
    if m < 3:
        y -= 1
        m += 12
    a = y // 100
    jgc = a - a // 4 - 2
    cjdn = math.floor(365.25 * (y + 4716)) + math.floor(30.6001 * (m + 1)) + d - jgc - 1524

    a = math.floor((cjdn - 1867216.25) / 36524.25)
    jgc = a - a / 4.0 + 1
    b = cjdn + math.floor(jgc) + 1524
    c = math.floor((b - 122.1) / 365.25)
    dd = math.floor(365.25 * c)
    month_idx = math.floor((b - dd) / 30.6001)
    day_of_month = int(b - dd - math.floor(30.6001 * month_idx))

    if month_idx > 13:
        c += 1
        month_idx -= 12
    month_idx -= 1
    greg_year = c - 4716

    mcjdn = cjdn - 2400000

    i = 0
    while i < len(ARRAY) and _index(i) <= mcjdn:
        i += 1

    iln = i + 16260
    ii = (iln - 1) // 12
    hijri_year = ii + 1
    hijri_month = iln - 12 * ii
    hijri_day = mcjdn - _index(i - 1) + 1
    length_of_month = _index(i) - _index(i - 1)
    wd = _gmod(cjdn + 1, 7)

    return HijriDate(hijri_year, hijri_month, hijri_day,
                     week_day=7 if wd == 0 else wd,
                     length_of_month=length_of_month)


def to_gregorian(year, month, day):
    """Hijri -> Gregorian, mirroring `HijriCalendar.hijriToGregorian`."""
    ii = year - 1
    iln = ii * 12 + 1 + (month - 1)
    i = iln - 16260
    mcjdn = day + _index(i - 1) - 1
    cjdn = mcjdn + 2400000
    z = math.floor(cjdn + 0.5)
    a = math.floor((z - 1867216.25) / 36524.25)
    a = z + 1 + a - math.floor(a / 4)
    b = a + 1524
    c = math.floor((b - 122.1) / 365.25)
    d = math.floor(365.25 * c)
    e = math.floor((b - d) / 30.6001)
    day_out = int(b - d - math.floor(e * 30.6001))
    month_out = int(e - (13 if e > 13.5 else 1))
    year_out = int(c - (4716 if month_out > 2.5 else 4715))
    if year_out <= 0:
        year_out -= 1
    return year_out, month_out, day_out


def format_date(hijri, pattern, locale):
    """`hijri.toFormat` for the patterns the app uses.

    Supported tokens: dd, d, DDDD, DD, MMMM, MM, m, yyyy, yy and literals.
    Arabic uses Arabic-Indic digits for numbers, month names stay Arabic.
    """
    day_s = eastern(hijri.day) if locale == "arabic" else str(hijri.day)
    year_s = eastern(hijri.year) if locale == "arabic" else str(hijri.year)
    weekday_names = STRINGS.hijri_pack(locale)
    days_long = weekday_names.get("days") or {}
    days_short = weekday_names.get("short_days") or {}

    out = pattern
    if "dd" in out:
        out = out.replace("dd", day_s, 1)
    elif "d" in out:
        out = out.replace("d", str(hijri.day), 1)

    if "DDDD" in out:
        out = out.replace("DDDD", days_long.get(str(hijri.week_day), ""), 1)
    elif "DD" in out:
        out = out.replace("DD", days_short.get(str(hijri.week_day), ""), 1)

    if "MMMM" in out:
        out = out.replace("MMMM", STRINGS.hijri_month(locale, hijri.month, short=False), 1)
    elif "MM" in out:
        out = out.replace("MM", STRINGS.hijri_month(locale, hijri.month, short=True), 1)

    if "yyyy" in out:
        out = out.replace("yyyy", year_s, 1)
    elif "yy" in out:
        out = out.replace("yy", year_s[-2:], 1)
    return out

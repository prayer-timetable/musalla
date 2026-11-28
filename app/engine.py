"""Prayer timetable engine — a port of prayer_timetable's map mode.

Mirrors `PrayerTimetable.map(...)` exactly as prayer-times-ireland calls it:

  * table row = day + hijriOffset (the app shifts the lookup, AGENTS.md)
  * +1 hour on every published time while Europe/Dublin is in DST
  * jamaah `afterthis` (adhan + offset) and `fixed` (wall clock, no DST shift)
  * a jamaah earlier than the adhan clamps the adhan to it
  * joinDhuhr / joinMaghrib replace the joined prayer with
    `<previous jamaah> + prayerLength`
  * Friday replaces Dhuhr with one or two Jumu'ah sittings
"""
import json
import os
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")
TZ = ZoneInfo("Europe/Dublin")
PRAYERS = ["fajr", "sunrise", "dhuhr", "asr", "maghrib", "isha"]
PRAYER_LENGTH_MIN = 10          # PrayerTimetable default `prayerLength`
OVERLAY_MINUTES = 10            # overlayAfterIqamahDuration
COUNTDOWN_SECONDS = 60          # prePrayerCountdownDuration

with open(os.path.join(DATA, "cities.json"), encoding="utf-8") as _fh:
    _CITIES = json.load(_fh)

CITY_IDS = [c["id"] for c in _CITIES["cities"]]
CITY_NAMES = {c["id"]: c["name"] for c in _CITIES["cities"]}


def city_table(city, year):
    """Leap maps for years divisible by four, like `isLeapProvider`."""
    variant = "leap" if year % 4 == 0 else "normal"
    table = _CITIES[variant].get(city) or _CITIES[variant]["dublin"]
    return table


def add_days(value, days):
    """Civil day stepping, so DST days of 23/25 hours keep their date."""
    return datetime.combine(value.date() + timedelta(days=days), value.time())


def is_dst(when):
    """True in Irish summer time.

    Do not test `dst()`: tzdata models Ireland as IST standard with a *negative*
    winter offset, so `dst()` is -1h in winter (truthy) and 0 in summer. The
    offset is the reliable signal, and +01:00 is exactly when the app adds an hour.
    """
    return when.replace(tzinfo=TZ).utcoffset() == timedelta(hours=1)


class Prayer:
    __slots__ = ("name", "prayer_time", "jamaah_time", "is_jamaah_on",
                 "original_index", "is_jummuah", "tomorrow")

    def __init__(self, name, prayer_time, jamaah_time, is_jamaah_on,
                 original_index, is_jummuah=False):
        self.name = name
        self.prayer_time = prayer_time
        self.jamaah_time = jamaah_time
        self.is_jamaah_on = is_jamaah_on
        self.original_index = original_index
        self.is_jummuah = is_jummuah
        # Set when this row is tomorrow's prayer shown at the top of today's
        # table (the Fajr the screen is counting down to).
        self.tomorrow = False

    @property
    def begin_time(self):
        """When the congregation actually starts (used by the countdown)."""
        if self.is_jummuah:
            return self.prayer_time
        return self.jamaah_time if self.is_jamaah_on else self.prayer_time

    def __repr__(self):
        return "<%s %s%s>" % (self.name, self.prayer_time.strftime("%H:%M"),
                              " jamaah %s" % self.jamaah_time.strftime("%H:%M")
                              if self.is_jamaah_on else "")


def build_day(day, settings, city, locale_names):
    """The six `Prayer` rows for a civil date, table mode."""
    table = city_table(city, day.year)
    adjusted = day + timedelta(days=int(settings.get("hijriOffset", 0)))
    row = table.get(str(adjusted.month), {}).get(str(adjusted.day))
    if row is None:
        row = table.get(str(adjusted.month), {}).get(str(min(adjusted.day, 28)), [[0, 0]] * 6)

    shift = 1 if is_dst(datetime.combine(adjusted, datetime.min.time()).replace(hour=3)) else 0

    jamaah_per = settings.get("jamaahPerPrayer") or [False] * 6
    methods = settings.get("jamaahMethods") or ["afterthis", "", "afterthis",
                                                "afterthis", "afterthis", "afterthis"]
    offsets = settings.get("jamaahOffsets") or [[0, 5], [0, 0], [0, 5], [0, 5], [0, 5], [0, 5]]

    out = []
    for index in range(6):
        hour, minute = row[index]
        prayer_time = datetime(adjusted.year, adjusted.month, adjusted.day,
                               hour, minute) + timedelta(hours=shift)

        is_on = bool(jamaah_per[index]) if index < len(jamaah_per) else False
        method = methods[index] if index < len(methods) else ""
        offset = offsets[index] if index < len(offsets) else [0, 0]

        jamaah_time = prayer_time
        if is_on and method == "afterthis":
            jamaah_time = prayer_time + timedelta(minutes=offset[0] * 60 + offset[1])
        elif is_on and method == "fixed":
            jamaah_time = datetime(prayer_time.year, prayer_time.month,
                                   prayer_time.day, offset[0], offset[1])
        if jamaah_time < prayer_time:
            prayer_time = jamaah_time

        out.append(Prayer(locale_names[index], prayer_time, jamaah_time, is_on, index))

    # Join prayers: Isha follows Maghrib's jamaah, Asr follows Dhuhr's.
    if settings.get("joinMaghrib"):
        joined = out[4].jamaah_time + timedelta(minutes=PRAYER_LENGTH_MIN)
        out[5].prayer_time = joined
        out[5].jamaah_time = joined
    if settings.get("joinDhuhr"):
        joined = out[2].jamaah_time + timedelta(minutes=PRAYER_LENGTH_MIN)
        out[3].prayer_time = joined
        out[3].jamaah_time = joined
    return out


def jummuah_sittings(settings):
    """Distinct Friday sittings as [(hour, minute)], first one first.

    Both flags can be on with the same time (a copied config, or a second
    sitting left enabled after it stopped being used). Identical times are one
    sitting, so the screen shows "Jummuah" rather than "Jummuah 1"/"Jummuah 2"
    stacked on the same minute.
    """
    raw = []
    if settings.get("jummuah1Enabled"):
        raw.append(settings.get("jummuahTime") or [13, 15])
    if settings.get("jummuah2Enabled"):
        raw.append(settings.get("jummuahTime2") or [14, 0])
    seen, unique = set(), []
    for hour, minute in raw:
        key = (int(hour), int(minute))
        if key not in seen:
            seen.add(key)
            unique.append(key)
    return unique


def displayed(prayers, settings, names, terms, day_is_friday):
    """Apply Jumu'ah substitution, exactly like `_buildDisplayedPrayers`."""
    if not prayers:
        return []
    if not (day_is_friday and (settings.get("jummuah1Enabled") or settings.get("jummuah2Enabled"))):
        return list(prayers)

    prefix = terms.get("jummuah", "Jummuah")
    minutes = int(settings.get("jummuahMinutes", 45))
    base = prayers[0].prayer_time.date()
    sittings = jummuah_sittings(settings)
    numbered = len(sittings) > 1

    out = []
    for index, prayer in enumerate(prayers):
        if index != 2:
            out.append(prayer)
            continue
        for number, (hour, minute) in enumerate(sittings, 1):
            start = datetime(base.year, base.month, base.day, hour, minute)
            name = ("%s %d" % (prefix, number)) if numbered else prefix
            out.append(Prayer(name, start, start + timedelta(minutes=minutes),
                              True, 2, True))
    return out


class Schedule:
    """Everything the screen needs for a given instant."""

    def __init__(self, now, settings, city, locale, strings, prefs=None):
        self.now = now
        self.settings = settings
        self.prefs = prefs or {}
        self.city = city
        self.city_name = CITY_NAMES.get(city, city)
        self.locale = locale
        terms = strings.terms(locale)
        names = strings.prayer_names(locale)

        today = now.date()
        tomorrow = today + timedelta(days=1)
        if today.month == 2 and today.day == 29:
            tomorrow = date(today.year, 3, 1)

        self.today_prayers = build_day(datetime.combine(today, datetime.min.time()),
                                       settings, city, names)
        self.today_displayed = displayed(
            self.today_prayers, settings, names, terms, today.weekday() == 4)
        self.tomorrow_displayed = displayed(
            build_day(datetime.combine(tomorrow, datetime.min.time()), settings, city, names),
            settings, names, terms, tomorrow.weekday() == 4)

        # The table keeps the *current* day until midnight: a hall screen should
        # not swap every row to the next day's times the moment Isha passes.
        # Only the NEXT block moves on, counting to tomorrow's Fajr and
        # labelling it TOMORROW (the app instead replaced `displayedPrayers`
        # with tomorrow's list at that point, which is what this departs from).
        self.prayers = list(self.today_displayed)

        self.next_index = -1
        for index, prayer in enumerate(self.prayers):
            cutoff = prayer.jamaah_time if prayer.is_jamaah_on else prayer.prayer_time
            if now < cutoff:
                self.next_index = index
                break
        # -1: every prayer today has passed, so the next one is tomorrow's.
        self.is_tomorrow = self.next_index < 0 and bool(self.tomorrow_displayed)
        if self.is_tomorrow:
            # Show that Fajr as the first row, marked TOMORROW, so the table and
            # the NEXT block carry the same time. The rest of the table stays on
            # today until midnight.
            fajr = self.tomorrow_displayed[0]
            fajr.tomorrow = True
            self.prayers[0] = fajr
            self.next_index = 0

        self.overlay = self._overlay(now, terms, names)
        self.countdown = None if self.overlay else self._countdown(now)

    # ---------------------------------------------------------------- internals

    def _overlay(self, now, terms, names):
        """Active in-progress prayer, or None (mirrors `activeOverlayPrayers`)."""
        if now.weekday() == 4:
            minutes = int(self.settings.get("jummuahMinutes", 45))
            prefix = terms.get("jummuah", "Jummuah")
            sittings = jummuah_sittings(self.settings)
            numbered = len(sittings) > 1
            for number, (hour, minute) in enumerate(sittings, 1):
                start = datetime(now.year, now.month, now.day, hour, minute)
                end = start + timedelta(minutes=minutes + OVERLAY_MINUTES)
                if start <= now < end:
                    label = ("%s %d" % (prefix, number)) if numbered else prefix
                    return Prayer(label, start, start + timedelta(minutes=minutes),
                                  True, 2, True)

        next_prayer = self.next_prayer
        if next_prayer and next_prayer.is_jamaah_on and not next_prayer.is_jummuah:
            if next_prayer.prayer_time <= now < next_prayer.jamaah_time:
                return None                     # iqamah still pending: no overlay

        for prayer in self.today_displayed:
            if prayer.original_index == 1 or prayer.is_jummuah:
                continue
            start = prayer.begin_time
            if start <= now < start + timedelta(minutes=OVERLAY_MINUTES):
                return prayer
        return None

    def _countdown(self, now):
        if not self.prefs.get("prePrayerCountdown"):
            return None
        prayer = self.next_prayer
        if prayer is None or prayer.original_index == 1:
            return None
        remaining = prayer.begin_time - now
        if timedelta(0) < remaining < timedelta(seconds=COUNTDOWN_SECONDS):
            return int(remaining.total_seconds())
        return None

    # ------------------------------------------------------------------ output

    @property
    def next_prayer(self):
        if self.is_tomorrow:
            return self.tomorrow_displayed[0] if self.tomorrow_displayed else None
        if 0 <= self.next_index < len(self.prayers):
            return self.prayers[self.next_index]
        return None

    def next_is_jamaah_pending(self):
        """Between the adhan and the iqamah.

        Matches `isJamaahPendingProvider` in the app: it only checks
        `isJamaahOn`, so a Jumu'ah sitting counts too (its countdown targets
        the iqamah).
        """
        prayer = self.next_prayer
        return bool(prayer and prayer.is_jamaah_on
                    and prayer.prayer_time <= self.now < prayer.jamaah_time)

    def target_time(self):
        """The time the countdown counts to (jamaah while pending)."""
        prayer = self.next_prayer
        if prayer is None:
            return None
        if prayer.is_jamaah_on and self.next_is_jamaah_pending():
            return prayer.jamaah_time
        return prayer.prayer_time

    def count_down(self):
        target = self.target_time()
        if target is None:
            return timedelta(0)
        return max(timedelta(0), target - self.now)

    def count_up(self):
        """Seconds since the previous prayer, for the progress bar."""
        previous = None
        for prayer in self.prayers:
            cutoff = prayer.jamaah_time if prayer.is_jamaah_on else prayer.prayer_time
            if self.now >= cutoff:
                if previous is None or cutoff > (previous.jamaah_time if previous.is_jamaah_on
                                                 else previous.prayer_time):
                    previous = prayer
        if previous is None:
            return timedelta(0)
        start = previous.jamaah_time if previous.is_jamaah_on else previous.prayer_time
        return self.now - start

    def percentage(self):
        down = self.count_down().total_seconds()
        up = self.count_up().total_seconds()
        total = down + up
        if total <= 0:
            return 0.0
        return max(0.0, min(100.0, 100.0 * up / total))

    def power_save(self, prefs=None):
        """Black the panel between Isha+N and Fajr-M, like `powerSaveActiveProvider`."""
        prefs = prefs or self.prefs
        if not prefs.get("powerSave"):
            return False
        isha = self.today_prayers[5]
        isha_time = isha.jamaah_time if isha.is_jamaah_on else isha.prayer_time
        fajr = self.today_prayers[0].prayer_time
        start = isha_time + timedelta(minutes=int(prefs.get("powerSaveAfterIsha", 30)))
        end = fajr - timedelta(minutes=int(prefs.get("powerSaveBeforeFajr", 30)))
        if self.now >= start:
            return True
        if self.now < end:
            # early morning: still after yesterday's Isha window
            yesterday = self.now - timedelta(days=1)
            table = city_table(self.city, yesterday.year)
            adjusted = yesterday.date() + timedelta(days=int(self.settings.get("hijriOffset", 0)))
            row = table.get(str(adjusted.month), {}).get(str(adjusted.day))
            if row:
                shift = 1 if is_dst(datetime.combine(adjusted, datetime.min.time()).replace(hour=3)) else 0
                hour, minute = row[5]
                y_isha = datetime(adjusted.year, adjusted.month, adjusted.day,
                                  hour, minute) + timedelta(hours=shift)
                return self.now >= y_isha + timedelta(
                    minutes=int(prefs.get("powerSaveAfterIsha", 30)))
        return False

"""Locales, prayer names and overlay lines for musalla.

All strings come from `data/strings.json`, exported verbatim from
prayer-times-ireland (`lib/store/box/translations.dart`) so the Python edition
shows exactly the same words as the Flutter app.
"""
import json
import os

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")

# Gregorian month names used by the app's date_format locales.
GREGORIAN = {
    "english": {
        "short": ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
        "long": ["January", "February", "March", "April", "May", "June", "July",
                 "August", "September", "October", "November", "December"],
        "days_short": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
        "days_long": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday",
                      "Saturday", "Sunday"],
    },
    "bosnian": {
        "short": ["jan", "feb", "mar", "apr", "maj", "jun",
                  "jul", "avg", "sep", "okt", "nov", "dec"],
        "long": ["januar", "februar", "mart", "april", "maj", "juni", "juli",
                 "avgust", "septembar", "oktobar", "novembar", "decembar"],
        "days_short": ["pon", "uto", "sri", "čet", "pet", "sub", "ned"],
        "days_long": ["ponedjeljak", "utorak", "srijeda", "četvrtak", "petak",
                      "subota", "nedjelja"],
    },
    "arabic": {
        "short": ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
                  "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"],
        "long": ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
                 "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"],
        "days_short": ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس",
                       "الجمعة", "السبت", "الأحد"],
        "days_long": ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس",
                      "الجمعة", "السبت", "الأحد"],
    },
}

# Words the Flutter app hardcodes in English rather than translating: the
# screen title, NEXT, the countdown's "in". The rest of the vocabulary comes
# from the app's own `terms`, so this table is only for what it never had.
UI_WORDS = {
    "english": {"prayer_times": "Prayer Times", "next": "NEXT", "in": "IN",
                "no_data": "No timetable data"},
    "bosnian": {"prayer_times": "Vremena namaza", "next": "SLJEDEĆI",
                "in": "ZA", "no_data": "Nema podataka"},
    "arabic": {"prayer_times": "أوقات الصلاة", "next": "التالي",
               "in": "بعد", "no_data": "لا توجد بيانات"},
}

EASTERN_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


def eastern(value):
    """Western digits -> Arabic-Indic, as the hijri package does for `ar`."""
    return str(value).translate(EASTERN_DIGITS)


def _normalise_hijri_names(raw):
    """The export keeps the package's const names; alias them to one shape."""
    out = {}
    for locale, pack in (raw or {}).items():
        merged = dict(pack)
        for target, candidates in (
                ("monthNames", ("monthNames", "arMonthNames", "bsMonthNames")),
                ("monthShortNames", ("monthShortNames", "arMonthShortNames",
                                     "bsMonthShortNames")),
                ("days", ("days", "wdNames", "arWkNames", "bsWdNames")),
                ("short_days", ("short_days", "shortWdNames", "arShortWdNames",
                                "bsShortWdNames"))):
            for candidate in candidates:
                if pack.get(candidate):
                    merged[target] = pack[candidate]
                    break
        out[locale] = merged
    return out


class Strings:
    def __init__(self):
        with open(os.path.join(DATA, "strings.json"), encoding="utf-8") as fh:
            payload = json.load(fh)
        self._all = payload["translations"]
        self.overlay = payload.get("overlay", {})
        self.hijri_names = _normalise_hijri_names(payload.get("hijriNames", {}))

    def translation(self, locale):
        return self._all.get(locale) or self._all["english"]

    def terms(self, locale):
        return self.translation(locale)["terms"]

    def prayer_names(self, locale):
        return self.translation(locale)["prayerNames"]

    def gregorian(self, locale, month):
        table = GREGORIAN.get(locale, GREGORIAN["english"])
        return table["short"][month - 1], table["long"][month - 1]

    def weekday(self, locale, weekday):
        """Long weekday name; `weekday` is Python's Monday=0."""
        table = GREGORIAN.get(locale, GREGORIAN["english"])
        return (table.get("days_long") or table["days_short"])[weekday]

    @staticmethod
    def ui(locale, key):
        words = UI_WORDS.get(locale) or UI_WORDS["english"]
        return words.get(key) or UI_WORDS["english"][key]

    def hijri_pack(self, locale):
        """App locales are english/arabic/bosnian; the hijri data is en/ar/bs."""
        key = {"english": "en", "arabic": "ar", "bosnian": "bs"}.get(locale, "en")
        return self.hijri_names.get(key) or self.hijri_names.get("en") or {}

    def hijri_month(self, locale, month, short=False):
        pack = self.hijri_pack(locale)
        key = "monthShortNames" if short else "monthNames"
        return (pack.get(key) or pack.get("monthNames") or {}).get(str(month), "")


STRINGS = Strings()


def overlay_countdown_lines(locale, extra_languages):
    """Same selection as `prayerBeginLines` in the app."""
    terms = STRINGS.terms(locale)
    if extra_languages:
        return STRINGS.overlay.get("countdown") or []
    return [{"text": terms.get("prayerWillBeginAfter", "Prayer will begin after:"),
             "fontFamily": "NotoNaskhArabic" if locale == "arabic" else "Lato",
             "direction": "rtl" if locale == "arabic" else "ltr"}]


def overlay_mobile_lines(locale, extra_languages):
    """Same selection as `mobileOffMessageLines` in the app."""
    terms = STRINGS.terms(locale)
    if extra_languages:
        return STRINGS.overlay.get("mobileOff") or []
    if locale == "english":
        arabic = STRINGS.terms("arabic")
        return [
            {"text": terms.get("pleaseTurnOffMobile", "").upper(),
             "fontFamily": "Lato", "direction": "ltr"},
            {"text": arabic.get("pleaseTurnOffMobile", ""),
             "fontFamily": "NotoNaskhArabic", "direction": "rtl"},
        ]
    text = terms.get("pleaseTurnOffMobile", "")
    if locale == "bosnian":
        text = text.upper()
    return [{"text": text,
             "fontFamily": "NotoNaskhArabic" if locale == "arabic" else "Lato",
             "direction": "rtl" if locale == "arabic" else "ltr"}]


def overlay_reason_lines(locale, extra_languages, prayer_index, is_jummuah,
                         jummuah_number="", localized_jummuah_name=""):
    """Same text as `mobileOffReasonLines`, including the EN/AR/UR/BN set."""
    terms = STRINGS.terms(locale)
    number = (" %s" % jummuah_number) if jummuah_number else ""
    urdu = STRINGS.overlay.get("urduPrayerNames") or []
    bengali = STRINGS.overlay.get("bengaliPrayerNames") or []
    arabic = STRINGS.terms("arabic")
    english = STRINGS.terms("english")

    if extra_languages:
        en_name = ("Jummuah%s" % number) if is_jummuah else \
            _cap(STRINGS.prayer_names("english")[prayer_index])
        ar_name = ("%s%s" % (arabic.get("jummuah", "الجمعة"), number)) if is_jummuah \
            else STRINGS.prayer_names("arabic")[prayer_index]
        ur_name = ("جمعہ%s" % number) if is_jummuah else (urdu[prayer_index] if urdu else "")
        bn_name = ("জুমআ%s" % number) if is_jummuah else (bengali[prayer_index] if bengali else "")
        return [
            {"text": ("%s in progress" % en_name) if is_jummuah else
                     ("%s %s %s" % (en_name, english.get("prayer", "prayer"),
                                    english.get("inProgress", "in progress"))),
             "fontFamily": "Lato", "direction": "ltr"},
            {"text": "%s %s %s" % (arabic.get("prayer", "صلاة"), ar_name,
                                   arabic.get("inProgress", "قائمة")),
             "fontFamily": "NotoNaskhArabic", "direction": "rtl"},
            {"text": "%s کی نماز جاری ہے" % ur_name,
             "fontFamily": "NotoNaskhArabic", "direction": "rtl"},
            {"text": "%s নামাজ চলছে" % bn_name,
             "fontFamily": "NotoSansBengali", "direction": "ltr"},
        ]

    names = STRINGS.prayer_names(locale)
    jummuah_name = localized_jummuah_name or ("%s%s" % (terms.get("jummuah", "Jummuah"), number))
    prayer_name = names[prayer_index] if prayer_index < len(names) else ""
    in_progress = terms.get("inProgress", "in progress")
    if locale == "arabic":
        text = ("%s %s %s" % (terms.get("prayer", "صلاة"),
                              jummuah_name if is_jummuah else prayer_name, in_progress))
    elif is_jummuah:
        text = "%s %s" % (jummuah_name, in_progress)
    else:
        text = "%s %s %s" % (_cap(prayer_name), terms.get("prayer", "prayer"), in_progress)

    lines = [{"text": text,
              "fontFamily": "NotoNaskhArabic" if locale == "arabic" else "Lato",
              "direction": "rtl" if locale == "arabic" else "ltr"}]
    if locale == "english":
        ar_name = ("%s%s" % (arabic.get("jummuah", "الجمعة"), number)) if is_jummuah \
            else STRINGS.prayer_names("arabic")[prayer_index]
        lines.append({
            "text": "%s %s %s" % (arabic.get("prayer", "صلاة"), ar_name,
                                  arabic.get("inProgress", "قائمة")),
            "fontFamily": "NotoNaskhArabic", "direction": "rtl",
        })
    return lines


def _cap(value):
    return value[:1].upper() + value[1:] if value else value


def font_file(family, bold=True):
    """Map the app's font families onto the files musalla ships."""
    if family == "NotoNaskhArabic":
        return "NotoNaskhArabic-Bold.ttf"
    if family == "NotoSansBengali":
        return "NotoSansBengali-Bold.ttf"
    return "Lato-Bold.ttf" if bold else "Lato-Regular.ttf"

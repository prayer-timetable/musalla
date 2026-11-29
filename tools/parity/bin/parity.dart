// Print prayer/jamaah times from prayer_timetable for a list of cases, so the
// Python engine in musalla can be diffed against the library the Flutter app uses.
//
//   dart run bin/parity.dart cities.json cases.json
//
// Both files are produced by tools/verify_parity.py.
import 'dart:convert';
import 'dart:io';

import 'package:prayer_timetable/prayer_timetable.dart';
import 'package:timezone/data/latest_all.dart' as tzdata;
import 'package:timezone/timezone.dart' as tz;

String hhmm(DateTime value) {
  final local = tz.TZDateTime.from(value, tz.getLocation('Europe/Dublin'));
  return '${local.hour.toString().padLeft(2, '0')}:${local.minute.toString().padLeft(2, '0')}';
}

void main(List<String> args) {
  tzdata.initializeTimeZones();
  final cities = jsonDecode(File(args[0]).readAsStringSync()) as Map<String, dynamic>;
  final cases = jsonDecode(File(args[1]).readAsStringSync()) as List<dynamic>;
  final out = <Map<String, dynamic>>[];

  for (final raw in cases) {
    final c = raw as Map<String, dynamic>;
    final city = c['city'] as String;
    final variant = (c['year'] as int) % 4 == 0 ? 'leap' : 'normal';
    final table = (cities[variant] as Map<String, dynamic>)[city] as Map<String, dynamic>;
    final settings = c['settings'] as Map<String, dynamic>;
    final date = tz.TZDateTime(
      tz.getLocation('Europe/Dublin'),
      c['year'] as int,
      c['month'] as int,
      c['day'] as int,
      3,
    );

    final timetable = PrayerTimetable.map(
      timetableMap: table,
      timezone: 'Europe/Dublin',
      year: date.year,
      month: date.month,
      day: date.day,
      hour: 3,
      jamaahOn: (settings['jamaahPerPrayer'] as List).any((v) => v == true),
      jamaahPerPrayer: List<bool>.from(settings['jamaahPerPrayer'] as List),
      jamaahMethods: List<String>.from(settings['jamaahMethods'] as List),
      jamaahOffsets: (settings['jamaahOffsets'] as List)
          .map((e) => List<int>.from(e as List))
          .toList(),
      joinMaghrib: settings['joinMaghrib'] as bool,
      joinDhuhr: settings['joinDhuhr'] as bool,
      hijriOffset: settings['hijriOffset'] as int,
    );

    out.add({
      'city': city,
      'year': c['year'],
      'month': c['month'],
      'day': c['day'],
      'prayers': timetable.current
          .map((p) => {
                'name': p.name,
                'adhan': hhmm(p.prayerTime),
                'iqamah': p.jamaahTime == p.prayerTime ? null : hhmm(p.jamaahTime),
              })
          .toList(),
    });
  }

  stdout.writeln(jsonEncode(out));
}

"""Built-in LAN admin page (stdlib only) with a live screen preview.

Serves the same settings as `musalla-admin` (the TUI) and `musalla-ctl`, so a masjid can
be configured from a phone on the same network:

  http://<pi-ip>:8080/            settings form
  http://<pi-ip>:8080/preview.png what the panel is showing now
  http://<pi-ip>:8080/status      JSON summary

Disable with `webAdmin: false` in the config or `MUSALLA_WEB=0`.
"""
import html
import io
import json
import os
import threading
import urllib.parse
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from config import PRESETS
from engine import CITY_IDS, CITY_NAMES, Schedule
from strings import STRINGS
from themes import THEMES
from version import describe

LOGO_PATH = os.environ.get("MUSALLA_LOGO", "/var/lib/musalla/logo.png")

PRAYER_LABELS = ["Fajr", "Sunrise", "Dhuhr", "Asr", "Maghrib", "Isha"]


def _page(cfg, message=""):
    prefs = cfg.prefs
    settings = cfg.settings

    def checked(value):
        return "checked" if value else ""

    def selected(value, current):
        return "selected" if str(value) == str(current) else ""

    theme_options = "".join(
        '<option value="%d" %s>%s</option>' % (i, selected(i, prefs.get("theme", 0)), t.name)
        for i, t in enumerate(THEMES.themes))
    city_options = "".join(
        '<option value="%s" %s>%s</option>' % (c, selected(c, prefs.get("city", "dublin")),
                                               CITY_NAMES.get(c, c))
        for c in CITY_IDS)
    locale_options = "".join(
        '<option value="%s" %s>%s</option>' % (loc, selected(loc, prefs.get("locale", "english")),
                                               loc.capitalize())
        for loc in ("english", "arabic", "bosnian"))
    preset_options = "".join(
        '<option value="%s">%s (%s)</option>' % (p["url"], p["name"], p["url"]) for p in PRESETS)

    rows = []
    for index, label in enumerate(PRAYER_LABELS):
        if index == 1:
            continue
        methods = settings["jamaahMethods"][index]
        offset = settings["jamaahOffsets"][index]
        rows.append("""
        <tr>
          <td>%s</td>
          <td><input type="checkbox" name="on%d" %s></td>
          <td>
            <select name="method%d">
              <option value="afterthis" %s>after adhan</option>
              <option value="fixed" %s>fixed time</option>
            </select>
          </td>
          <td><input type="number" name="h%d" min="0" max="23" value="%d" style="width:4em"></td>
          <td><input type="number" name="m%d" min="0" max="59" value="%d" style="width:4em"></td>
        </tr>""" % (label,
                    index, checked(settings["jamaahPerPrayer"][index]),
                    index, selected("afterthis", methods or "afterthis"),
                    selected("fixed", methods or "afterthis"),
                    index, offset[0], index, offset[1]))

    body = """
<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Musalla — admin</title>
<style>
 body {{ font: 15px/1.45 system-ui, sans-serif; margin: 0; background: #101216; color: #e8eaee; }}
 header {{ padding: 16px 20px; background: #171a20; border-bottom: 1px solid #262a31;
           display: flex; gap: 16px; align-items: center; }}
 header h1 {{ font-size: 17px; margin: 0; }}
 main {{ padding: 20px; max-width: 900px; }}
 section {{ background: #171a20; border: 1px solid #262a31; border-radius: 10px;
            padding: 16px 20px; margin-bottom: 18px; }}
 h2 {{ font-size: 14px; text-transform: uppercase; letter-spacing: .06em;
       color: #97a0ad; margin: 0 0 12px; }}
 label {{ display: block; margin: 10px 0 4px; color: #b7bfca; font-size: 13px; }}
 input[type=text], input[type=number], select {{
   background: #0e1014; color: #e8eaee; border: 1px solid #2c313a;
   border-radius: 6px; padding: 7px 9px; font: inherit; }}
 input[type=text] {{ width: min(100%, 34em); }}
 table {{ width: 100%; border-collapse: collapse; }}
 th, td {{ text-align: left; padding: 6px 8px; border-bottom: 1px solid #23262c; }}
 th {{ font-size: 12px; color: #8b93a0; text-transform: uppercase; }}
 button {{ background: #2f7d4f; color: #fff; border: 0; border-radius: 8px;
           padding: 11px 18px; font: inherit; font-weight: 600; cursor: pointer; }}
 button.secondary {{ background: #2b3038; }}
 .row {{ display: flex; gap: 18px; flex-wrap: wrap; }}
 .row > div {{ flex: 1 1 240px; }}
 .muted {{ color: #8b93a0; font-size: 12px; }}
 .msg {{ background: #1d2a1f; border: 1px solid #2f5d3a; color: #b8e6c4;
         padding: 10px 14px; border-radius: 8px; margin-bottom: 16px; }}
 img {{ max-width: 100%; border-radius: 8px; border: 1px solid #262a31; }}
 a {{ color: #7fc4ff; }}
</style></head>
<body>
<header><h1>Musalla — admin</h1><span class="muted">{version}</span>
  <span class="muted">{}</span>
  <a href="/preview.png" target="_blank">preview</a>
  <a href="/status">status</a>
</header>
<main>
{}
<form method="post" action="/save">
  <section>
    <h2>Screen</h2>
    <div class="row">
      <div>
        <label>Layout</label>
        <select name="orientation">
          <option value="portrait" {}>Portrait (full height)</option>
          <option value="landscape" {}>Landscape (split screen)</option>
          <option value="auto" {}>Auto (from panel)</option>
        </select>
        <label>Panel rotation (for a TV mounted sideways)</label>
        <select name="rotation">{}</select>
      </div>
      <div>
        <label>Theme</label>
        <select name="theme">{}</select>
        <label>Language</label>
        <select name="locale">{}</select>
      </div>
    </div>
    <div class="row" style="margin-top:12px">
      <div>
        <label>Organisation name</label>
        <input type="text" name="orgName" value="{}">
        <label>City</label>
        <select name="city">{}</select>
      </div>
      <div>
        <label><input type="checkbox" name="showMobileMessage" {}> "Turn off mobile" screen at iqamah</label>
        <label><input type="checkbox" name="prePrayerCountdown" {}> 60-second countdown before prayer</label>
        <label><input type="checkbox" name="extraOverlayLanguages" {}> Extra overlay languages (AR, UR, BN)</label>
        <label><input type="checkbox" name="powerSave" {}> Power save between Isha and Fajr</label>
        <label>starts (mins after Isha)</label>
        <input type="number" name="powerSaveAfterIsha" min="0" max="240" value="{}" style="width:5em">
        <label>ends (mins before Fajr)</label>
        <input type="number" name="powerSaveBeforeFajr" min="0" max="240" value="{}" style="width:5em">
      </div>
    </div>
  </section>

  <section>
    <h2>Jamaah</h2>
    <table>
      <tr><th>Prayer</th><th>On</th><th>Method</th><th>Hours</th><th>Mins</th></tr>
      {}
    </table>
    <div class="row" style="margin-top:12px">
      <div>
        <label><input type="checkbox" name="joinDhuhr" {}> Join Dhuhr and Asr</label>
        <label><input type="checkbox" name="joinMaghrib" {}> Join Maghrib and Isha</label>
      </div>
      <div>
        <label>Hijri offset (days)</label>
        <select name="hijriOffset">{}</select>
      </div>
    </div>
  </section>

  <section>
    <h2>Jumu'ah</h2>
    <div class="row">
      <div>
        <label><input type="checkbox" name="jummuah1Enabled" {}> First Jumu'ah</label>
        <input type="text" name="jummuahTime" value="{:02d}:{:02d}" style="width:6em">
      </div>
      <div>
        <label><input type="checkbox" name="jummuah2Enabled" {}> Second Jumu'ah</label>
        <input type="text" name="jummuahTime2" value="{:02d}:{:02d}" style="width:6em">
      </div>
      <div>
        <label>Khutbah length (mins)</label>
        <input type="number" name="jummuahMinutes" min="5" max="120" value="{}">
      </div>
    </div>
  </section>

  <section>
    <h2>Online settings</h2>
    <label><input type="checkbox" name="online" {}> Fetch jamaah settings from a server</label>
    <label>URL</label>
    <input type="text" name="url" value="{}">
    <p class="muted">Presets: {} — last fetch {}</p>
    <p class="muted">While online, jamaah fields above are overwritten hourly.</p>
  </section>

  <button type="submit">Save</button>
  <button class="secondary" type="submit" formaction="/sync">Save and fetch now</button>
</form>
</main></body></html>
""".format(
        html.escape(cfg.path),
        '<div class="msg">%s</div>' % html.escape(message) if message else "",
        "selected" if prefs.get("orientation") == "portrait" else "",
        "selected" if prefs.get("orientation") == "landscape" else "",
        "selected" if prefs.get("orientation") == "auto" else "",
        "".join('<option value="%d" %s>%d°</option>' % (r, selected(r, prefs.get("rotation", 0)), r)
                for r in (0, 90, 180, 270)),
        theme_options, locale_options,
        html.escape(prefs.get("orgName", "")), city_options,
        checked(prefs.get("showMobileMessage")), checked(prefs.get("prePrayerCountdown")),
        checked(prefs.get("extraOverlayLanguages")), checked(prefs.get("powerSave")),
        int(prefs.get("powerSaveAfterIsha", 30)), int(prefs.get("powerSaveBeforeFajr", 30)),
        "".join(rows),
        checked(settings.get("joinDhuhr")), checked(settings.get("joinMaghrib")),
        "".join('<option value="%d" %s>%+d</option>' % (d, selected(d, settings.get("hijriOffset", 0)), d)
                for d in (-2, -1, 0, 1, 2)),
        checked(settings.get("jummuah1Enabled")),
        int(settings["jummuahTime"][0]), int(settings["jummuahTime"][1]),
        checked(settings.get("jummuah2Enabled")),
        int(settings["jummuahTime2"][0]), int(settings["jummuahTime2"][1]),
        int(settings.get("jummuahMinutes", 45)),
        checked(prefs.get("online")), html.escape(prefs.get("url", "")),
        ", ".join(p["name"] for p in PRESETS), settings.get("fetchedTime", "-"),
        version=describe(),
    )
    return body


def _apply(cfg, form):
    """Turn the posted form into typed config values (same rules as the app)."""
    def has(name):
        return name in form

    def num(name, default=0, low=None, high=None):
        try:
            value = int(form.get(name, default))
        except (TypeError, ValueError):
            value = default
        if low is not None:
            value = max(low, value)
        if high is not None:
            value = min(high, value)
        return value

    def hhmm(name, default):
        raw = (form.get(name) or "").strip()
        try:
            hour, minute = raw.split(":")
            return [max(0, min(23, int(hour))), max(0, min(59, int(minute)))]
        except (ValueError, AttributeError):
            return list(default)

    values = {
        "theme": num("theme", 0, 0, len(THEMES.themes) - 1),
        "orgName": (form.get("orgName") or "").strip(),
        "city": form.get("city") or "dublin",
        "locale": form.get("locale") or "english",
        "orientation": form.get("orientation") or "portrait",
        "rotation": num("rotation", 0),
        "showMobileMessage": has("showMobileMessage"),
        "prePrayerCountdown": has("prePrayerCountdown"),
        "extraOverlayLanguages": has("extraOverlayLanguages"),
        "powerSave": has("powerSave"),
        "powerSaveAfterIsha": num("powerSaveAfterIsha", 30, 0, 240),
        "powerSaveBeforeFajr": num("powerSaveBeforeFajr", 30, 0, 240),
        "online": has("online"),
        "url": (form.get("url") or "").strip() or "http://127.0.0.1/",
        "hijriOffset": num("hijriOffset", 0, -2, 2),
        "joinDhuhr": has("joinDhuhr"),
        "joinMaghrib": has("joinMaghrib"),
        "jummuah1Enabled": has("jummuah1Enabled"),
        "jummuah2Enabled": has("jummuah2Enabled"),
        "jummuahTime": hhmm("jummuahTime", [13, 15]),
        "jummuahTime2": hhmm("jummuahTime2", [14, 0]),
        "jummuahMinutes": num("jummuahMinutes", 45, 5, 120),
    }

    per, methods, offsets = [], [], []
    for index in range(6):
        if index == 1:
            per.append(False)
            methods.append("")
            offsets.append([0, 0])
            continue
        per.append(has("on%d" % index))
        method = form.get("method%d" % index) or "afterthis"
        methods.append("afterthis" if method == "afterthis" else "fixed")
        offsets.append([num("h%d" % index, 0, 0, 23), num("m%d" % index, 0, 0, 59)])

    values.update({
        "jamaahPerPrayer": per,
        "jamaahMethods": methods,
        "jamaahOffsets": offsets,
    })
    return values


def _preview_png(cfg):
    """Render the current screen, using the same code path as the daemon."""
    import kiosk
    layout, size = kiosk.layout_for(cfg)
    _, _, image = kiosk.frame(cfg, kiosk.now_dublin(), size, layout)
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


class Handler(BaseHTTPRequestHandler):
    cfg = None

    def log_message(self, fmt, *args):
        pass

    def _send(self, status, body, content_type="text/html; charset=utf-8"):
        payload = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            query = urllib.parse.parse_qs(parsed.query)
            return self._send(200, _page(self.cfg, (query.get("message") or [""])[0]))
        if parsed.path == "/preview.png":
            try:
                return self._send(200, _preview_png(self.cfg), "image/png")
            except Exception as exc:
                return self._send(500, "preview failed: %s" % exc, "text/plain")
        if parsed.path == "/status":
            now = datetime.now()
            schedule = Schedule(now, self.cfg.settings, self.cfg.prefs.get("city", "dublin"),
                                self.cfg.prefs.get("locale", "english"),
                                STRINGS, self.cfg.prefs)
            payload = {
                "config": self.cfg.path,
                "now": now.isoformat(timespec="seconds"),
                "city": schedule.city_name,
                "next": str(schedule.next_prayer),
                "overlay": str(schedule.overlay) if schedule.overlay else None,
                "countdown": schedule.countdown,
                "power_save": schedule.power_save(),
                "version": describe(),
                "online": self.cfg.prefs.get("online"),
                "fetched": self.cfg.settings.get("fetchedTime"),
            }
            return self._send(200, json.dumps(payload, indent=2), "application/json")
        return self._send(404, "not found", "text/plain")

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length).decode("utf-8", "replace")
        form = {k: v[0] for k, v in urllib.parse.parse_qs(raw, keep_blank_values=True).items()}
        values = _apply(self.cfg, form)
        self.cfg.set(**values)

        message = "Saved."
        if self.path.startswith("/sync"):
            message = "Saved. " + self.cfg.sync(forced=True)
        return self._redirect(message)

    def _redirect(self, message):
        self.send_response(303)
        self.send_header("Location", "/?message=" + urllib.parse.quote(message))
        self.end_headers()


def start(cfg, port=8080, host="0.0.0.0"):
    Handler.cfg = cfg
    server = ThreadingHTTPServer((host, port), Handler)
    return server


def start_in_thread(cfg, port=8080, host="0.0.0.0"):
    if os.environ.get("MUSALLA_WEB", "1") == "0" or not cfg.prefs.get("webAdmin", True):
        return None
    server = start(cfg, port, host)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    print("web admin: http://%s:%d/" % (host if host != "0.0.0.0" else "this-host", port),
          flush=True)
    return server

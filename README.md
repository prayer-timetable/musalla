# Prayer Times Ireland — `neo` (framebuffer edition)

The same app as [`prayer-times-ireland`](../prayer-times-ireland), drawing
straight into `/dev/fb0`: **no X, no Wayland, no browser, no compositor**.

```
systemd → neo-display.py → /dev/fb0
```

Same cities, same tables, same jamaah/join/Jumu'ah rules, same Hijri calendar,
same 13 themes, same multilingual overlays. Only the rendering stack changed.

---

## What it is

| | prayer-times-ireland (Flutter) | neo (this) |
|---|---|---|
| Stack | Flutter + GTK on X/Wayland | Python 3 + Pillow → `/dev/fb0` |
| RAM | ~300 MB+ | ~50 MB |
| Boot | desktop session | `multi-user.target`, ~15 s |
| Input | mouse/keyboard | SSH (TUI), LAN web page, `neo-ctl` |
| Timetable | `prayer_timetable` Dart | ported 1:1, verified against Dart |

**Proof of parity:** `tools/verify_parity.py` runs the Dart library the Flutter
app uses and neo's engine over the same matrix — 28 cities × 8 dates (both DST
changes, a leap day, a Friday, both solstices) × 4 setting sets — and diffs
every time:

```
OK: 10752 times identical across 896 cases
```

Re-run it after any change to `app/engine.py`.

## Install on a Pi

```bash
scp -r neo pi@<host>:~/
ssh pi@<host> 'cd ~/neo && sudo ./install.sh'
```

The installer:

1. checks `python3` + Pillow (installs `python3-pil fonts-dejavu-core tzdata`
   only if missing) and reports whether Pillow has `raqm` (Arabic shaping)
2. installs the app to `/usr/local/lib/prayer-times-neo`, plus `neo-ctl`,
   `neo-admin`, `neo-fb-capture` in `/usr/local/bin`
3. writes a default `/etc/prayer-times-neo/config.json` (never overwrites one)
4. enables `neo-display.service` and `wifi-unblock.service`
5. disables `lightdm`, `display-manager`, `getty@tty1`; sets `multi-user.target`
6. starts the display and prints the LAN admin URL

Verify **from the glass**, not from the service:

```bash
sudo neo-fb-capture                 # stride- and rotation-aware -> /tmp/true_screen.png
scp pi@<host>:/tmp/true_screen.png .
```

## Layouts

Both are selectable in the admin (`orientation`), and both use the 13 themes.

**Portrait (1080×1920)** — one column: organisation, dates, `NEXT` + big time,
countdown/clock band, then the timetable.

**Landscape (1920×1080)** — split screen: left half is organisation, dates,
live clock, `NEXT` and countdown; **right half is the timetable**, full height,
next row highlighted. `rotation` (0/90/180/270) rotates in memory, so a TV
mounted sideways can show the portrait layout on a 1920×1080 panel with no
`xrandr`.

The 1 Hz update only rewrites the countdown/clock band (and only that part of
the rotated panel), so the SD card sees no writes and the CPU stays cool.

## Themes

All 13 themes from the app are here, and each one now has its **own**
background colour — no `#FFFFFF` canvas, no two themes sharing a beige, no
flattened `#000000`:

```
Default #AABECF   Olive #CFC7AA   Classic #2D3142   Dusk #9BA4EE
Dawn    #B2E3FF   Pastel #EDD8A9  Lime    #A2EC9D   Lilac #CFB4FE
Sunny   #FFE793   Gray   #AAB5CF  Midnight #182166  Maroon #511313
Dzemat  #195498
```

`ScreenPalette` in `app/themes.py` rebuilds what the Flutter app achieved with
layered `primary`/`primaryContainer` and a dark stroke on accent text, then
enforces contrast with a binary search on HSL lightness:

| Element | Target |
|---|---|
| prayer names, times, clocks | **>= 7:1** on canvas and panel |
| dates, Hijri line, column headers, `--` | **>= 4.5:1** |
| `NEXT`, countdown, accent text | **>= 4.5:1** |
| next-prayer row text | **>= 4.5:1** (it uses the accent on the canvas) |
| landscape panel | **>= 1.25:1** against the canvas |

```bash
python3 tools/verify_themes.py          # table + pass/fail for all 13
```

It fails the build if a theme turns white, duplicates another's canvas, or drops
below a target — the audit that produced the table above.

## Overlays

Same three states as the app, all **light-on-dark** regardless of theme:

| State | When | Content |
|---|---|---|
| `countdown` | last 60 s before adhan/iqamah (optional) | "Prayer will begin after:" + `59…0`, or EN/AR/UR/BN |
| `in-progress` | 10 min from iqamah (optional) | phones-off icon, "Please turn off your mobile phones", "<prayer> prayer in progress", EN/AR/UR/BN |
| `power-save` | Isha+N → Fajr−M (optional) | black frame + panel blanking |

Arabic, Urdu and Bengali are shaped with HarfBuzz/FriBidi through Pillow's
`raqm` support, using the same fonts the Flutter app bundles.

## Configure

Three front ends, one `/etc/prayer-times-neo/config.json`, picked up by the
display within a second.

### `neo-admin` (SSH TUI)

```
1 Prayer & Screen   2 City   3 Theme & Branding   4 Locale & System
↑↓ move   ←→ change   Enter edit/toggle   q quit
```

Covers everything the Flutter settings screen does: online mode + server
presets, per-prayer jamaah (on/method/hours/mins), hijri offset, join prayers,
Jumu'ah 1 & 2, layout + rotation, screen options, power save, city, theme,
organisation name, language.

On a Friday, Dhuhr is replaced by one row per enabled sitting. **One sitting is
just `Jummuah`** (no number); two distinct times become `Jummuah 1` and
`Jummuah 2`. If both flags are on at the same time they are one sitting, so the
screen never shows two rows for the same minute. `tools/verify_jumuah.py`
covers the four combinations and the in-progress overlay.

### LAN web admin (`http://<pi-ip>:8080/`)

Same settings as a form, plus `/preview.png` — a live render of what the panel
is showing — and `/status` as JSON. Turn it off with `neo-ctl set webAdmin false`
or `NEO_WEB=0`.

> There is no authentication. It is meant for the masjid LAN. If the Pi is
> reachable from a wider network, set `webAdmin: false` or firewall port 8080.

### `neo-ctl` (scripts, SSH)

```bash
neo-ctl status
neo-ctl set orientation landscape rotation 90
neo-ctl set city cork theme 3 locale bosnian
neo-ctl jamaah fajr on fixed 6 30 dhuhr on afterthis 0 10
neo-ctl preset icci --online
neo-ctl sync --force
neo-ctl render --at 2026-11-27T12:50 --out /tmp/frame.png
```

## Develop on a laptop

No framebuffer needed; `--out` renders a PNG.

```bash
cd app
python3 neo_display.py --render-at 2026-11-27T14:30 --out /tmp/frame.png
python3 neo_display.py --render-at 2026-11-27T07:30:18 --out /tmp/countdown.png
python3 neo_display.py --dump --render-at 2026-11-27T14:30
python3 neo_display.py --dry-run            # loops, prints redraws, never writes fb0

cd ..
python3 tools/demo.py --date 2026-11-27 --all-themes   # full state tour + contact sheet
python3 tools/measure_1hz.py --seconds 60
```

Arch/Omarchy: `sudo pacman -S python-pillow tzdata` (Pillow from the distro is
built with raqm; a source build needs `libraqm`).

## Test in a VM

`tools/vm_smoke.sh` boots a Debian 13 arm64 cloud image headless, installs neo
with `install.sh`, and then proves the display is alive:

```bash
# Arch: sudo pacman -S qemu-system-aarch64 edk2-aarch64 qemu-img
# optional, for a real /dev/fb0 in the guest:
#   sudo pacman -S qemu-hw-display-virtio-gpu
./tools/vm_smoke.sh --keep
```

It checks that the image boots with systemd, the unit installs and starts, the
sink changes every second (the 1 Hz band), the frame is not blank, the 1 Hz
strip has content, `neo-ctl status` reports a schedule, `:8080/status` and
`/preview.png` answer, and the journal is free of tracebacks. The frame it pulls
back lands in the work dir as `panel.png`.

Without the virtio-gpu package QEMU has no display device in this build, so the
script points `NEO_FB` at a file for the service and exercises the same sink
code; `/dev/fb0` itself is then only covered by the real Pi.

**A cloud image will not give you `/dev/fb0` by itself.** Debian's
`+deb13-cloud-arm64` kernel is trimmed and ships no `virtio_gpu` module, so the
GPU attaches (a third `virtio` device appears) but no DRM node is created. Install
the generic kernel inside the guest first:

```bash
sudo apt-get install -y --no-install-recommends linux-image-arm64 && sudo reboot
```

Then `-device virtio-gpu-device,xres=1080,yres=1920` produces a 1080x1920
`/dev/fb0` and `neo-fb-capture` reads it back.

## Data and where it comes from

`data/` is generated from the Flutter app so the two can never drift:

```bash
python3 tools/export_from_flutter.py --app ../prayer-times-ireland
```

| File | Source |
|---|---|
| `cities.json` | `lib/store/res/cities/*.dart` + `cities-leap/*.dart` (28 cities each) |
| `themes.json` | `lib/theme/theme.dart` (13 themes incl. `dzematTheme`) |
| `strings.json` | `lib/store/box/translations.dart` (EN/AR/BS terms, EN/AR/UR/BN overlays) |
| `hijri.json` | `hijri_date` package (Umm al-Qura lunar table) |

Re-run the exporter and `verify_parity.py` after any upstream change; both are
cheap and catch drift immediately.

## Framebuffer details worth knowing

- Reads `virtual_size`, `stride` and `bits_per_pixel` from sysfs at start, so
  the same code works on a 1080p portrait panel, a 1920×1080 TV and a 16 bpp
  fbdev emulation. Rows are written **through the stride**; a tightly packed
  write shears the image.
- `NEO_FB` points the sink at another device or a plain file (that is how the
  VM and the tests run).
- Console blanking and the fbcon cursor are suppressed on every full write.
- Power-save mode blanks the panel through `/sys/class/graphics/fb0/blank`.

## Service

```bash
systemctl status neo-display
journalctl -u neo-display -f
sudo systemctl restart neo-display
```

Config lives outside the unit, so edits take effect without a restart.

## Not implemented yet

- Direct KMS/DRM dumb-buffer output. Every Raspberry Pi OS image ships fbdev
  emulation (`/dev/fb0`) on `vc4-kms-v3d`, and this is what neo uses. If you run
  a kernel built without `CONFIG_FB`, tell me and I'll add the ioctl path.
- Per-prayer overlay length (10 min is a constant, like the app's
  `overlayAfterIqamahDuration`).

## Files

```
app/
  neo_display.py      daemon + --once/--render-at/--dump/--dry-run
  engine.py           timetable port (parity-tested against prayer_timetable)
  hijri.py            Umm al-Qura conversion + formatting
  themes.py           13 themes + OverlayPalette
  strings.py          locales and multilingual overlay lines
  render_portrait.py  portrait layout + 1 Hz band
  render_landscape.py landscape split layout + 1 Hz band
  render_overlays.py  countdown / in-progress / power-save
  fb_sink.py          /dev/fb0 (stride, bpp, rotation) or PNG sink
  config.py           config.json + online settings sync
  web_admin.py        LAN admin + /preview.png
  tui_admin.py        neo-admin (curses)
  ctl.py              neo-ctl
data/                 generated JSON (cities, themes, strings, hijri)
fonts/                Lato, Noto Naskh Arabic, Noto Sans Bengali (OFL)
assets/logo.png       default mark, replaceable
systemd/              neo-display.service, wifi-unblock.service
tools/                export_from_flutter, verify_parity, verify_themes, demo,
                      verify_jumuah, fb_true, measure_1hz, vm_test
install.sh            Pi installer
```

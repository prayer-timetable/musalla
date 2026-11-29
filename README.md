# Musalla — prayer times for the wall

A hall screen that draws straight into `/dev/fb0`: **no X, no Wayland, no
browser, no compositor**.

```
systemd → kiosk.py → /dev/fb0
```

It shows the same timetable as the
[`prayer-times-ireland`](https://gitlab.com/prayer-timetable/prayer-times-ireland)
Flutter app — same cities, same tables, same jamaah/join/Jumu'ah rules, same
Hijri calendar, same 13 themes, same multilingual overlays. Only the rendering
stack changed.

> **Repository:** [github.com/prayer-timetable/musalla](https://github.com/prayer-timetable/musalla) —
> issues and merge requests belong there. A snapshot is kept on
> [GitLab](https://gitlab.com/prayer-timetable/musalla), updated by hand with
> `git push gitlab --all --tags` (GitLab only supports push mirroring, which
> would overwrite GitHub, so the mirror is not enabled). MIT.
>
> **Currently for Irish masjids only.** The timetable data is the Irish one
> (28 cities). Everything else — themes, languages, layouts, Wi-Fi, the image
> builder — is not Ireland-specific. [What another country needs](#currently-irish-masjids-only).

## Screenshots

| Portrait, 1080 × 1920 | Landscape, 1920 × 1080 |
|---|---|
| ![Portrait timetable](docs/images/portrait.png) | ![Landscape timetable](docs/images/landscape.png) |

| A dark theme | At prayer time | Settings on the panel |
|---|---|---|
| ![Midnight theme](docs/images/dark.png) | ![Phones-off overlay](docs/images/overlay.png) | ![Wi-Fi settings](docs/images/settings.png) |

These are the project's own output, not mock-ups: `tools/demo.py` renders the
timetables and overlays, and the settings shot is the panel with sample networks
in place of whatever a radio finds.

## Currently: Irish masjids only

`data/cities.json` carries the published tables for 28 Irish cities, and the
engine is a port of the `prayer_timetable` package that the Flutter app uses.
There is no data for a timetable outside Ireland yet, so the city picker only
offers Irish cities.

Adding another country is a data change, not a rendering one: a table in the
same shape (city → month → day → the six times, with the DST shift the Irish
data applies) plus the city in that list. The calculation only reads the table.
A table for your city in an issue is the fastest way to get it in.

---

## What it is

| | prayer-times-ireland (Flutter) | musalla (this) |
|---|---|---|
| Stack | Flutter + GTK on X/Wayland | Python 3 + Pillow → `/dev/fb0` |
| RAM | ~300 MB+ | ~50 MB |
| Boot | desktop session | `multi-user.target`, ~15 s |
| Input | mouse/keyboard | a keyboard at the panel (Space), SSH (TUI), LAN web page, `musalla-ctl` |
| Timetable | `prayer_timetable` Dart | ported 1:1, verified against Dart |

**One deliberate departure:** after the last prayer the app replaces the whole
table with tomorrow's times. musalla keeps **today's rows until midnight** — a hall
screen should not swap every row the moment Isha passes — and moves on just the
prayer being counted down to: the **first row becomes tomorrow's Fajr**, tagged
`TOMORROW` and marked as next, so the table and the `NEXT` block always carry the
same time. At midnight the day rolls over and the tag disappears. Everything
else (times, names, Jumu'ah, overlays) matches; `tools/verify_day.py` pins the
boundary.

**Proof of parity:** `tools/verify_parity.py` runs the Dart library the Flutter
app uses and musalla's engine over the same matrix — 28 cities × 8 dates (both DST
changes, a leap day, a Friday, both solstices) × 4 setting sets — and diffs
every time:

```
OK: 10752 times identical across 896 cases
```

Re-run it after any change to `app/engine.py`.

## Getting started

Three ways in, all documented as they are used:

| I want to… | Read |
|---|---|
| **burn a card and go** | [docs/BURNING.md](docs/BURNING.md) — Imager or `dd`, first boot, Wi-Fi before boot |
| **build my own image** (own user, password, hostname, country) | [docs/BUILDING.md](docs/BUILDING.md) |
| **install onto a Pi that already runs Raspberry Pi OS** | below |

### The short version

```bash
# build a card image on a Linux box (root: it mounts a disk image)
sudo ./tools/build_image.sh             # -> resources/musalla-image/musalla-pi.img.zip

# or flash the zip straight away
unzip -p musalla-pi.img.zip | sudo dd of=/dev/sdX bs=4M status=progress conv=fsync
```

First boot takes 2–3 minutes (the filesystem is expanded), then the timetable
appears; `pi` / `prayer` over SSH, change it with `passwd`. With no keyboard,
put `musalla-wifi.txt` (`ssid=` / `password=`) on the card's boot partition before
the first boot and it joins by itself.

### Install on an existing Pi

```bash
scp -r musalla pi@<host>:~/
ssh pi@<host> 'cd ~/musalla && sudo ./install.sh'
```

The installer:

1. checks `python3` + Pillow (installs `python3-pil fonts-dejavu-core tzdata`
   only if missing) and reports whether Pillow has `raqm` (Arabic shaping)
2. installs the app to `/usr/local/lib/musalla`, plus `musalla-ctl`,
   `musalla-admin`, `musalla-fb-capture` and `musalla-wifi-provision` in `/usr/local/bin`
3. writes a default `/etc/musalla/config.json` (never overwrites one)
4. reports which Wi-Fi backend it found (`nmcli`, `wpa_cli`, or neither)
5. enables `musalla.service`, `wifi-unblock.service` and the optional
   `musalla-wifi-provision.service` (the `musalla-wifi.txt` on the boot partition)
6. disables `lightdm`, `display-manager`, `getty@tty1`; sets `multi-user.target`
7. starts the display and prints the LAN admin URL — on a booted system; when
   run inside an image being built it only enables the units

Verify **from the glass**, not from the service:

```bash
sudo musalla-fb-capture                 # stride- and rotation-aware -> /tmp/true_screen.png
scp pi@<host>:/tmp/true_screen.png .
```

### Then

[USING.md](docs/USING.md) covers the panel (Space), the LAN page, `musalla-admin`,
`musalla-ctl`, Wi-Fi and updates.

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

## Languages

Three locales, all of them the screen and not just the prayer names: English,
Bosnian and Arabic. What changes with the language:

| | English | Bosnian | Arabic |
|---|---|---|---|
| title | Prayer Times | Vremena namaza | أوقات الصلاة |
| date | Saturday, 28 Nov 2026 | subota, 28 nov 2026 | السبت، 28 نوفمبر 2026 |
| next | NEXT | SLJEDEĆI | التالي |
| … tomorrow | NEXT · TOMORROW | SLJEDEĆI · SUTRA | التالي · غداً |
| countdown | IN 09:20:14 | ZA 09:20:14 | بعد 09:20:14 |
| columns | PRAYER / ADHAN / IQAMAH | NAMAZ / EZAN / IKAMET | صلاة / أذان / إقامة |
| footer | Today @ Dublin | Danas @ Dublin | اليوم @ Dublin |
| overlays | Prayer will begin after: | Namaz će početi za: | ستبدأ الصلاة بعد: |

The settings screen itself (panel and `musalla-admin`) stays in English: it is the
admin surface, and translating forty field labels is a different job from the
timetable on the wall. The words above are the display.

The weekday comes from the locale table rather than `strftime`, which is always
English. Bosnian keeps days and months lower case, Arabic uses its own comma and
is drawn RTL, and Arabic text uses Noto Naskh — Lato has no Arabic glyphs, so
drawing it in Lato is what produced rows of `□` boxes.

**The bundled Lato is the full OFL font, not the app's subset.** The Flutter app
ships a subset with no `č` (U+010D), so "početi" renders as "po□eti" there;
`tools/verify_i18n.py` checks every string the screen can print against the font
that draws it, and fails on a missing glyph.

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

Four front ends, one `/etc/musalla/config.json`, picked up by the
display within a second. The field list itself lives in one place
(`app/settings_model.py`), so the panel and the SSH TUI cannot disagree.

### On the panel (a keyboard plugged into the Pi)

**Press Space** while the timetable is showing and the settings appear on the
screen itself, in the current theme. Space or Esc closes them and the timetable
repaints.

```
Space / Esc   open and close
Up / Down     move between rows
Left / Right  change the value (toggle, cycle, ±1)
Enter         toggle or apply; on a text row, edit it
Tab           jump to the next section
```

Editing a text row (organisation name, server URL, Jumu'ah time): the value is
replaced as you type, `Backspace` edits, `Enter` saves, `Esc` cancels. Every
change is written to `config.json` immediately, so it survives a power cut and
the next frame shows it.

The display reads the keyboard straight from `/dev/input/event*` (evdev) —
there is no terminal and no X. Mice, power buttons and other EV_KEY devices are
ignored: only a device that reports KEY_SPACE counts as a keyboard.
`journalctl -u musalla` logs `keyboard: <name> (/dev/input/eventN)` at
start-up, or `none attached`.

Running the display as a non-root user needs that user in the `input` group:

```bash
sudo usermod -aG input "$USER"      # then log out and back in
```

### `musalla-admin` (SSH TUI)

```
1 Prayer & Screen   2 City   3 Theme & Branding   4 Locale & System   5 Wi-Fi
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

### Wi-Fi (the panel, or `musalla-admin` → `5`)

The box does not assume a wired LAN. On the panel, **Space → Tab ×4** lands on
**WI-FI**: the current connection with its address, a *Scan for networks* row,
and the strongest networks the radio can hear, sorted by signal.

```
WI-FI
Connection                     connected to Mosque · 192.168.8.42
Scan for networks
Mosque                                          87%  WPA2
Cafe Guest                                      62%  open
DIRECT-printer                                  41%  WPA2
```

`Up/Down` to pick one, `Enter` to join. A secured network asks for the password
on the row (masked with `•`), `Enter` joins, `Esc` cancels; an open network
joins straight away. On the panel, scanning and connecting run in the
background, so the clock keeps ticking and the screen stays responsive, and the
result replaces the notice at the foot of the screen, e.g.
`· connected to Mosque (192.168.8.42)`. In `musalla-admin` they wait in the terminal
like any other command.

- **Backend:** NetworkManager via `nmcli` (Raspberry Pi OS Bookworm+ and
  Omarchy). Images still on `wpa_supplicant` + `dhcpcd` fall back to `wpa_cli`,
  which saves the network with `save_config`. When there is nothing to choose
  from the section says which it is: **"no Wi-Fi device on this machine"** (a
  VM, a Pi with the radio disabled, a board without one) or **"no NetworkManager
  or wpa_supplicant (install network-manager)"** — never an empty list.
- **Credentials** are handed to NetworkManager, which stores them in
  `/etc/NetworkManager/system-connections/` (mode 600). They are not written to
  `config.json` and never appear on the screen unmasked.
- **The LAN page is the one thing that needs a network already** — if the Pi has
  never joined one, the panel (or `musalla-admin` over a cable) is how you get it on.

`tools/verify_wifi.py` covers the parsing (escaped colons, duplicate BSSIDs,
hidden SSIDs, `wpa_cli` signal mapping) and the whole flow — scan, pick, type a
password, see the result — with no radio touched.

### LAN web admin (`http://<pi-ip>:8080/`)

Same settings as a form, plus `/preview.png` — a live render of what the panel
is showing — and `/status` as JSON. Turn it off with `musalla-ctl set webAdmin false`
or `MUSALLA_WEB=0`.

> There is no authentication. It is meant for the masjid LAN. If the Pi is
> reachable from a wider network, set `webAdmin: false` or firewall port 8080.

### `musalla-ctl` (scripts, SSH)

```bash
musalla-ctl status
musalla-ctl set orientation landscape rotation 90
musalla-ctl set city cork theme 3 locale bosnian
musalla-ctl jamaah fajr on fixed 6 30 dhuhr on afterthis 0 10
musalla-ctl preset icci --online
musalla-ctl sync --force
musalla-ctl render --at 2026-11-27T12:50 --out /tmp/frame.png
```

## Develop on a laptop

No framebuffer needed; `--out` renders a PNG.

```bash
cd app
python3 kiosk.py --render-at 2026-11-27T14:30 --out /tmp/frame.png
python3 kiosk.py --render-at 2026-11-27T07:30:18 --out /tmp/countdown.png
python3 kiosk.py --dump --render-at 2026-11-27T14:30
python3 kiosk.py --dry-run            # loops, prints redraws, never writes fb0
python3 kiosk.py --settings --out /tmp/settings.png            # the panel's settings screen
python3 kiosk.py --settings --keys tab,down,right --out /tmp/s.png  # ... posed with keys

cd ..
python3 tools/demo.py --date 2026-11-27 --all-themes   # full state tour + contact sheet
python3 tools/measure_1hz.py --seconds 60
```

Arch/Omarchy: `sudo pacman -S python-pillow tzdata` (Pillow from the distro is
built with raqm; a source build needs `libraqm`).

## Test in a VM

`tools/vm_smoke.sh` boots a Debian 13 arm64 cloud image headless, installs musalla
with `install.sh`, and then proves the display is alive:

```bash
# Arch: sudo pacman -S qemu-system-aarch64 edk2-aarch64 qemu-img
# optional, for a real /dev/fb0 in the guest:
#   sudo pacman -S qemu-hw-display-virtio-gpu
./tools/vm_smoke.sh --keep
```

It checks that the image boots with systemd, the unit installs and starts, the
sink changes every second (the 1 Hz band), the frame is not blank, the 1 Hz
strip has content, `musalla-ctl status` reports a schedule, `:8080/status` and
`/preview.png` answer, and the journal is free of tracebacks. The frame it pulls
back lands in the work dir as `panel.png`.

Without the virtio-gpu package QEMU has no display device in this build, so the
script points `MUSALLA_FB` at a file for the service and exercises the same sink
code; `/dev/fb0` itself is then only covered by the real Pi.

**A cloud image will not give you `/dev/fb0` by itself.** Debian's
`+deb13-cloud-arm64` kernel is trimmed: no `virtio_gpu`, so the GPU attaches and
nothing binds it. Two steps are needed, and neither is obvious.

1. Install the generic kernel **and make the guest boot it** — the cloud image's
   GRUB entry pins its own kernel, so installing alone changes nothing
   (`/proc/cmdline` still shows `+deb13-cloud-arm64`). Select the advanced entry,
   or drop the cloud kernel:

   ```bash
   sudo apt-get install -y --no-install-recommends linux-image-arm64
   sudo sed -i 's/^GRUB_DEFAULT=.*/GRUB_DEFAULT="1>2"/' /etc/default/grub
   sudo update-grub && sudo reboot        # 1>2 = Advanced options > the generic kernel
   ```

2. Give it a display device that Linux binds **without** a virtio driver:
   `-device ramfb`. edk2 hands the framebuffer to Linux as `efifb`, so
   `/dev/fb0` appears at whatever mode the firmware chose (800x600 here).

```bash
qemu-system-aarch64 -M virt -cpu max -m 2048 -smp 4 \
  -bios /usr/share/edk2/aarch64/QEMU_EFI.fd \
  -drive if=virtio,format=qcow2,file=disk.qcow2 \
  -device ramfb -display vnc=127.0.0.1:1 \
  -device virtio-net-pci,netdev=n0 -netdev user,id=n0,hostfwd=tcp::2222-:22
```

`-device virtio-gpu-device` is tempting but lands on an ACPI virtio-mmio
transport whose device never binds (it shows as a `virtio` device with no
`driver` link), so `/dev/fb0` stays absent. On Arch the PCI flavour is a
*separate* package — `qemu-hw-display-virtio-gpu` ships only the mmio device,
`qemu-hw-display-virtio-gpu-pci` adds `virtio-gpu-pci` — and neither adds a
local UI backend (`-display help` still lists `none`), so plan on `ramfb` or a
remote console.

The framebuffer is then a different size from the layout canvas (800x600 vs
1080x1920), which the sink scales — including the 1 Hz band, which would
otherwise be written in the wrong place. That is worth exercising: reading
`virtual_size` as one `"800,600"` file rather than a directory is what made the
sink fall back to 1080x1920 and fail with `OSError: [Errno 27] File too large`
on a panel of any other size.

### Typing into the guest

There is no keyboard device the guest can bind, so the test injects keys with
`uinput` — a real kernel input device, so the display's evdev reader sees it
exactly like a USB keyboard:

```bash
ssh -p 2222 musalla@127.0.0.1 'sudo modprobe uinput'
ssh -p 2222 musalla@127.0.0.1 \
  'sudo python3 ~/musalla/tools/uinput_keys.py --delay 4 space'
journalctl -u musalla | grep settings      # -> settings open (space on the panel)
```

`tools/vm_smoke.sh` does all of this: it boots the guest, installs musalla, presses
Space, checks the journal and that the panel changed, presses it again, and
saves what the framebuffer showed to `panel.png` / `panel-settings.png`.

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
- `MUSALLA_FB` points the sink at another device or a plain file (that is how the
  VM and the tests run).
- Only the countdown band and the clock are rewritten each second
  (`render_band` / `render_clock`); the whole frame is written when anything
  else changes. `tools/verify_ticks.py` proves each strip is pixel-identical to
  the frame region it claims — a stale clock and a band over the table both come
  from getting that wrong.
- Console blanking and the fbcon cursor are suppressed on every full write.
- Power-save mode blanks the panel through `/sys/class/graphics/fb0/blank`.

## Versioning and updates

`VERSION` at the top of the tree is the number; `install.sh` copies it next to
the app, so an installed box knows what it is running. It is shown in the
panel's settings (**Version**, e.g. `0.1.0 (a1b2c3d)`), by `musalla-ctl status`,
on the LAN page and in `/status`. The commit suffix only appears when the code
is running from a checkout — which is how a bug report gets matched to a commit
between releases.

Updating is a git pull and a reinstall:

```bash
musalla-update --check      # is there anything newer upstream?
sudo musalla-update         # pull + install.sh; the display restarts
```

The first run clones the repository into `/var/lib/musalla/src` (needs `git`
and network); later runs fetch. `--branch`, `--repo` and `--src` override the
defaults. A freshly flashed card and an updated box converge on the same tree,
because the update runs the same installer the image build does.

**Releasing:** bump `VERSION`, commit, tag `vX.Y.Z`, push the tag. Only running
`install.sh` changes what a box reports, so the tag is what tells people what
they have.

## Service

```bash
systemctl status musalla
journalctl -u musalla -f
sudo systemctl restart musalla
```

Config lives outside the unit, so edits take effect without a restart.

The unit runs as root (it owns `/dev/fb0` and `/dev/input`), so the panel's
keyboard needs no extra group. `Conflicts=getty@tty1.service` keeps the console
getty away from the framebuffer; there is no TTY involved in showing settings —
Space draws them on the panel instead.

## Not implemented yet

- Direct KMS/DRM dumb-buffer output. Every Raspberry Pi OS image ships fbdev
  emulation (`/dev/fb0`) on `vc4-kms-v3d`, and this is what musalla uses. If you run
  a kernel built without `CONFIG_FB`, tell me and I'll add the ioctl path.
- Per-prayer overlay length (10 min is a constant, like the app's
  `overlayAfterIqamahDuration`).
- Wi-Fi on the **LAN web page**. The panel and `musalla-admin` can join a network;
  the web page is deliberately left out because it is only reachable once the
  box is already on a network (a chicken-and-egg page would be the one thing you
  cannot use). `musalla-wifi.txt` on the boot partition covers the keyboard-less
  case.
- OTA updates. Updating is `git pull` (or a new image); the unit restarts
  itself if it ever dies.

## Checks

None of these need a framebuffer, a radio or a Pi — they drive the real code
headlessly and fail loudly:

```bash
python3 tools/verify_parity.py            # every time against the Dart library
python3 tools/verify_themes.py            # 13 themes: distinct canvases, contrast
python3 tools/verify_day.py               # today's table, tomorrow's Fajr, Isha's rule
python3 tools/verify_ticks.py             # 1 Hz strips match the frame pixel for pixel
python3 tools/verify_settings.py          # panel: key map, every row reachable, caret, save
python3 tools/verify_i18n.py              # labels in each locale + no missing glyphs
python3 tools/verify_wifi.py              # scan/join against recorded nmcli/wpa_cli output
python3 tools/verify_jumuah.py            # one sitting vs two, duplicates, overlay
python3 tools/verify_version.py           # one version everywhere + the updater
```

`tools/vm_smoke.sh` is the end-to-end one: it boots the arm64 VM, installs,
checks the 1 Hz band, presses Space, and pulls the frame back.

## Files

```
app/
  kiosk.py      daemon + --once/--render-at/--dump/--dry-run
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
  tui_admin.py        musalla-admin (curses over SSH)
  wifi.py             scan / join Wi-Fi (nmcli, wpa_cli fallback)
  settings_model.py   the fields themselves (TUI + panel share this)
  settings_panel.py   the same fields drawn on /dev/fb0 (Space)
  keys.py             evdev keyboard reader (no X, no tty)
  ctl.py              musalla-ctl
data/                 generated JSON (cities, themes, strings, hijri)
fonts/                Lato, Noto Naskh Arabic, Noto Sans Bengali (OFL)
assets/logo.png       default mark, replaceable
systemd/              musalla, wifi-unblock, musalla-wifi-provision
tools/                build_image.sh, musalla-update.sh, musalla-wifi-provision.sh,
                      export_from_flutter,
                      verify_parity, verify_themes, demo, verify_jumuah,
                      verify_day, verify_settings, verify_ticks, verify_i18n,
                      verify_wifi, verify_version, fb_true, uinput_keys,
                      measure_1hz, vm_smoke.sh, vm_test.sh
VERSION               the version an installed box reports
install.sh            Pi installer
docs/                 BURNING.md, BUILDING.md, USING.md, images/
LICENSE               MIT
```

## License

MIT — see [LICENSE](LICENSE). Use it, change it, ship it; keep the copyright
notice with substantial copies.

The timetable maths is a port of the `prayer_timetable` Dart package, and the
translations come from `prayer-times-ireland`; both are MIT too. The bundled
fonts (Lato, Noto Naskh Arabic, Noto Sans Bengali) are under the SIL Open Font
License, in `app/fonts/OFL.txt`.

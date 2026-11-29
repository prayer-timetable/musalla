# Using it

The box shows the timetable and nothing else. Everything below is optional
administration.

## On the panel (a keyboard plugged into the Pi)

**Press Space** and the settings appear on the glass, in the current theme.
Space or Esc closes them.

```
Space / Esc   open and close
Up / Down     move between rows
Left / Right  change the value (toggle, cycle, ±1)
Enter         toggle or apply; on a text row, edit it
Tab           jump to the next section
```

Sections: **Prayer & Screen**, **City**, **Theme & Branding**,
**Locale & System**, **Wi-Fi**. Changes are written to
`/etc/musalla/config.json` immediately — no save button, no restart.

Editing a text row: the old value is replaced as you type, `Backspace` edits,
`Enter` saves, `Esc` cancels.

## On the network

Once the Pi is on Wi-Fi or a cable:

| | |
|---|---|
| `http://<pi-ip>:8080/` | the settings as a form |
| `http://<pi-ip>:8080/preview.png` | what the panel is showing |
| `http://<pi-ip>:8080/status` | the same as JSON |
| `ssh pi@<pi-ip>` | shell (password set when the image was built) |

> The LAN page has **no authentication**. It is meant for the masjid LAN. If the
> box is reachable from a wider network, turn it off:
> `musalla-ctl set webAdmin false` (or `webAdmin: false` in the config).

## Wi-Fi

Three ways, all writing the same NetworkManager profile:

1. **Panel** — Space, Tab ×4, pick the network, Enter, type the password.
   The list is the 8 strongest signals; the connected one is at the top.
2. **SSH** — `musalla-admin`, tab `5`, same list.
3. **Boot partition** — `musalla-wifi.txt` (`ssid=` / `password=`) on the card,
   joined on the next boot. For a box with no keyboard at all.

The **Connection** row shows the address it got. If the box has no radio it says
`no Wi-Fi device on this machine`; if the tooling is missing it says what to
install. Never an empty list pretending there are no networks.

## `musalla-admin` (SSH)

```
1 Prayer & Screen   2 City   3 Theme & Branding   4 Locale & System   5 Wi-Fi
↑↓ move   ←→ change   Enter edit/toggle   q quit
```

Same fields as the panel, in a terminal — useful over SSH.

## `musalla-ctl` (scripts)

```bash
musalla-ctl status
musalla-ctl set orientation landscape rotation 90
musalla-ctl set city cork theme 3 locale bosnian
musalla-ctl jamaah fajr on fixed 6 30
musalla-ctl preset icci --online
musalla-ctl sync --force
musalla-ctl render --at 2026-11-27T12:50 --out /tmp/frame.png
```

## The service

```bash
systemctl status musalla
journalctl -u musalla -f
sudo systemctl restart musalla
```

It restarts itself if it ever dies, and starts at boot. Config lives outside the
unit, so edits take effect without a restart.

## Updating

```bash
musalla-update --check      # anything newer upstream?
sudo musalla-update         # pull + reinstall; the display restarts itself
```

The first run clones the repository into `/var/lib/musalla/src`; later runs
fetch. The version you are running is in the panel's settings
(**Space → Tab ×3 → Version**), in `musalla-ctl status`, and on the LAN page —
quote it in a bug report and the commit is known.

If you prefer to do it by hand it is the same thing:

```bash
cd /var/lib/musalla/src && git pull && sudo ./install.sh
```

Or rebuild the image with [BUILDING.md](BUILDING.md) and reflash.

## When something looks wrong

| Symptom | First thing to try |
|---|---|
| Black screen | `sudo journalctl -u musalla -n 50`; `sudo musalla-fb-capture` and look at the PNG |
| Wrong desk/theme/language | `musalla-ctl status` shows what it thinks it should be |
| Panel ignores the keyboard | `journalctl -u musalla | grep keyboard` — it logs the device it found, or `none attached` |
| Wi-Fi will not join | panel → Wi-Fi → *Scan for networks*; `nmcli device wifi list` over SSH |
| Screen blank after a while | `omarchy`? no — this is not a desktop: check `/sys/class/graphics/fb0/blank` is `0`, and that power-save is off in the settings |
| Clock stops ticking | `systemctl status musalla`; the 1 Hz tick is the service |

`musalla-fb-capture` reads the framebuffer with its real stride and rotation, so the
PNG is exactly what the panel shows — the fastest way to see a screen you cannot
stand in front of.

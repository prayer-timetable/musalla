# Building the SD-card image

`tools/build_image.sh` turns the official Raspberry Pi OS Lite (arm64) image
into a card that boots straight into the timetable: the app installed, the
display enabled, a user, SSH, Wi-Fi tooling and the console quietened.

You only need this if you want your own defaults (user, password, hostname,
country) or a rebuild. Otherwise burn a prebuilt image — see
[BURNING.md](BURNING.md).

## What you need

- A Linux machine **with root** (the script mounts a disk image).
- `qemu-user-static` on an x86_64 host, with binfmt registered — the usual
  `qemu-user-static` / `qemu-user-static-binfmt` packages. On arm64 (including
  a Pi or the project's own QEMU rehearsal box) the install runs natively and
  is several times faster.
- ~8 GB free disk and internet access for the base image (550 MB, cached in the
  work directory afterwards).

```bash
# Arch
sudo pacman -S qemu-user-static qemu-user-static-binfmt
# Debian/Ubuntu
sudo apt install qemu-user-static binfmt-support
```

## Build

```bash
git clone https://github.com/prayer-timetable/musalla.git
cd musalla
sudo ./tools/build_image.sh
```

(Clone from either host — they hold the same commits. GitHub is where
development happens and where merge requests go; the GitLab copy is a snapshot
pushed by hand, because GitLab's only mirroring direction would overwrite
GitHub. The project was called `neo` until 2026-11-29; the old URLs redirect,
and nothing in the current tree uses the old name.)

It fetches the latest Raspberry Pi OS Lite (arm64) image, installs musalla into it,
and leaves:

```
  image : ../resources/musalla-image/musalla-pi.img.zip     (~950 MB)
  sha256: ...
  user  : pi  password: prayer
```

Options (all optional):

| | |
|---|---|
| `--base FILE.img.xz` | use an image you already downloaded instead of fetching |
| `--out FILE` | where to write it (`.zip` or `.img.xz`); default `resources/musalla-image/musalla-pi.img.zip` |
| `--user NAME` | account name, default `pi` |
| `--password PASS` | account password, default `prayer` |
| `--hostname NAME` | default `prayer` |
| `--country XX` | Wi-Fi regulatory domain, default `IE` |
| `--ssh-key FILE` | install a public key (key + password login) |
| `--no-ssh-key` | explicit: password only (the default) |
| `--shrink` | shrink the root filesystem (smaller download, slower build) |
| `--work DIR` | scratch directory, default `/var/tmp/musalla-image` |

Example — your own credentials and country, reusing a downloaded image:

```bash
sudo ./tools/build_image.sh \
  --base ~/Downloads/2026-10-06-raspios-trixie-arm64-lite.img.xz \
  --user masjid --password 'change me' --hostname prayer --country IE
```

## What it changes on top of `install.sh`

| | |
|---|---|
| display | `musalla.service` enabled, getty/lightdm/display-manager disabled, `multi-user.target` |
| user | created with `sudo`, `netdev`, `input`, video/audio groups |
| SSH | enabled; password login written explicitly in `/etc/ssh/sshd_config.d/10-musalla.conf` |
| Wi-Fi | regulatory domain set, `wifi.powersave = 2` (a wall screen never sleeps the radio) |
| console | `consoleblank=0`, `disable_splash=1`, `boot_delay=0` |
| first boot | fresh `machine-id` and SSH host keys; `musalla-wifi.txt.example` on the boot partition |

It finishes by mounting **its own output** read-only and checking the app, the
fonts, the config, the user, the units and the boot tweaks are in it. A build
that would produce a card that does not boot fails here instead.

## Test the build without a Pi

The project keeps a QEMU rehearsal script that boots the same kind of arm64
image, installs, checks the 1 Hz band and presses Space on the panel:

```bash
./tools/vm_smoke.sh --keep      # needs qemu-system-aarch64 + edk2
```

See the *Test in a VM* section of the README for what it proves and the
`ramfb`/`GRUB_DEFAULT` details a cloud image needs.

## Troubleshooting

| Symptom | Cause |
|---|---|
| `run as root` | run it with `sudo` |
| `exec format error` in the chroot | `qemu-user-static` missing or binfmt not registered on an x86_64 host |
| `checksum mismatch on the download` | retry; it verifies the published `.sha256` |
| `curl: (56) … unexpected eof` | transient network; the script retries, or pass `--base` with a cached file |
| `ERROR: the image is missing: …` | the build did not complete as expected — that is the check doing its job; open an issue with the list |
| `a loop device is still attached` | a previous run died; the next run detaches it automatically, or `sudo losetup -D` |

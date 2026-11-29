# Burning the image and the first boot

Everything here happens on your own computer; the Pi only needs the card.

## 1. Write the card

You need the image (`musalla-pi.img.zip`) and a card of **8 GB or more**.

**Raspberry Pi Imager** (easiest, Windows/macOS/Linux)

1. *Choose OS* → scroll to the bottom → **Use custom** → pick `musalla-pi.img.zip`.
   Do not unzip it first; Imager accepts the `.zip` as it is.
2. *Choose storage* → your card.
3. **Write**.

**Command line**

```bash
unzip -p musalla-pi.img.zip | sudo dd of=/dev/sdX bs=4M status=progress conv=fsync
```

Replace `/dev/sdX` with the card (`lsblk` shows it). On macOS the device is
`/dev/rdiskN` and you use `sudo dd if=/dev/rdiskN …` after unzipping.

Check the download first, if you like:

```bash
sha256sum musalla-pi.img.zip      # compare with the .sha256 file next to it
```

## 2. Wi-Fi before the first boot (optional, no keyboard needed)

The card's boot partition is FAT and readable on any computer. Rename
`musalla-wifi.txt.example` to `musalla-wifi.txt` and fill it in:

```
ssid=MasjidGuest
password=secret
```

Leave the password line empty for an open network. The first boot joins it and
renames the file to `musalla-wifi.txt.done`, so it is tried once.

Without a file, join later from the panel (**Space → Tab ×4**) if a keyboard is
attached, or over SSH with `musalla-wifi` once the box is on a cable.

## 3. Power on

Put the card in the Pi, connect the screen, power it up.

- The first boot takes **2–3 minutes**: the root filesystem is expanded to the
  card, then the timetable appears and stays up.
- Nothing else runs — no desktop, no login prompt on the screen.
- If you gave it Wi-Fi, the address is on the panel's settings screen
  (**Connection** row) and on `http://<pi-ip>:8080/`.

If the screen stays black:

```bash
# from another computer on the same network
ssh pi@<pi-ip>            # password: see below
sudo journalctl -u musalla -n 50
sudo musalla-fb-capture       # writes /tmp/true_screen.png
musalla-ctl status
```

`musalla-fb-capture` reads the framebuffer through its real stride and rotation, so
the PNG is what the panel is actually showing even when you cannot see it.

## 4. Log in and change the password

```
user:     pi
password: prayer        (or whatever was passed to --password when building)
```

```bash
ssh pi@<pi-ip>
passwd                  # do this first
```

SSH is password-only in the shipped image on purpose: the image must not carry
the builder's key. If you prefer keys:

```bash
ssh-copy-id pi@<pi-ip>
sudo sh -c 'echo "PasswordAuthentication no" \
  > /etc/ssh/sshd_config.d/10-musalla.conf' && sudo systemctl restart ssh
```

Only do that once the key works — otherwise you lock yourself out.

## 5. What next

- [USING.md](USING.md) — the panel, the web page, the SSH TUI, updates
- [BUILDING.md](BUILDING.md) — build your own image with your own settings

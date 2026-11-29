#!/usr/bin/env python3
"""Capture what the panel is actually showing, honouring stride and bpp.

The only honest verification: writing a tightly packed buffer shears the image
whenever the hardware stride is larger than width*bpp.

  sudo python3 tools/fb_true.py                     # -> /tmp/true_screen.png
  sudo python3 tools/fb_true.py --rotation 90 --out /tmp/frame.png
"""
import argparse
import os

from PIL import Image

SYSFS = "/sys/class/graphics/fb0"


def read(path, default=None, cast=int):
    try:
        with open(path) as fh:
            return cast(fh.read().strip())
    except (OSError, ValueError):
        return default


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--device", default=os.environ.get("MUSALLA_FB", "/dev/fb0"))
    ap.add_argument("--rotation", type=int, default=0,
                    help="undo this rotation (same value as the display setting)")
    ap.add_argument("--out", default="/tmp/true_screen.png")
    args = ap.parse_args()

    # `virtual_size` is a single file: "800,600".
    try:
        with open(os.path.join(SYSFS, "virtual_size")) as fh:
            width, height = [int(part) for part in
                             fh.read().strip().replace("x", ",").split(",")[:2]]
    except (OSError, ValueError):
        width = height = None
    stride = read(os.path.join(SYSFS, "stride"))
    bpp = read(os.path.join(SYSFS, "bits_per_pixel"), 32)

    if not width or not height:
        raise SystemExit("no framebuffer geometry at %s" % SYSFS)
    stride = stride or width * (bpp // 8)
    row_bytes = width * (bpp // 8)

    with open(args.device, "rb") as fh:
        data = fh.read(stride * height)

    rows = bytearray()
    for y in range(height):
        start = y * stride
        rows += data[start:start + row_bytes]

    mode = "BGR;16" if bpp == 16 else "BGRX"
    image = Image.frombytes("RGB", (width, height), bytes(rows), "raw", mode)

    if args.rotation in (90, 180, 270):
        image = image.rotate(args.rotation, expand=True)

    image.save(args.out)
    print("virtual_size=%dx%d stride=%d bpp=%d read=%d bytes (tight would be %d)"
          % (width, height, stride, bpp, len(data), row_bytes * height))
    print("rotation=%d -> %s %s" % (args.rotation, args.out, image.size))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

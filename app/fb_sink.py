"""Framebuffer sinks: /dev/fb0 with the real stride, or a PNG for testing.

No X, no compositor. Reading `/sys/class/graphics/fb0/{virtual_size,stride,
bits_per_pixel}` at runtime means the same code works on a 1080p portrait panel,
a 1920x1080 TV, and a 16bpp fbdev emulation.

`MUSALLA_FB` overrides the device (a regular file is fine, which is how the VM tests
run without a real panel). `MUSALLA_ROTATION` / the `rotation` setting rotates in
memory, so a TV mounted sideways can show the portrait layout with no xrandr.
"""
import os

from PIL import Image

FB = os.environ.get("MUSALLA_FB", "/dev/fb0")
SYSFS = "/sys/class/graphics/fb0"

SUPPORTED_BPP = (16, 32)


def _read(path, default=None, cast=int):
    try:
        with open(path) as fh:
            return cast(fh.read().strip())
    except (OSError, ValueError):
        return default


def _read_size(path):
    """`virtual_size` is one file holding "800,600" — not a directory.

    Reading it as `<virtual_size>/0` fails, which used to leave the geometry at
    the 1080x1920 default: harmless on the portrait panel it was written for,
    but a stretched 8 MB write (and `OSError: [Errno 27] File too large`) on any
    framebuffer of a different size.
    """
    try:
        with open(path) as fh:
            text = fh.read().strip()
    except OSError:
        return 0, 0
    parts = [item for item in text.replace("x", ",").replace(" ", ",").split(",")
             if item.strip()]
    try:
        return int(parts[0]), int(parts[1])
    except (IndexError, ValueError):
        return 0, 0


class Framebuffer:
    def __init__(self, device=FB):
        self.device = device
        self.is_sysfs = device.startswith("/dev/fb")
        self.width, self.height = _read_size(os.path.join(SYSFS, "virtual_size"))
        self.bpp = _read(os.path.join(SYSFS, "bits_per_pixel"), 32)
        self.stride = _read(os.path.join(SYSFS, "stride"), self.width * (self.bpp // 8))

        if not self.width or not self.height:
            self.width, self.height = (1080, 1920)
            self.stride = self.width * 4
        if self.bpp not in SUPPORTED_BPP:
            self.bpp = 32
        self.bytes_per_pixel = self.bpp // 8
        if not self.stride or self.stride < self.width * self.bytes_per_pixel:
            self.stride = self.width * self.bytes_per_pixel

    # ------------------------------------------------------------------ helpers

    def encode(self, image):
        """PIL image -> bytes padded to the hardware stride."""
        if self.bpp == 16:
            payload = image.convert("RGB").tobytes("raw", "BGR;16")
        else:
            payload = image.convert("RGB").tobytes("raw", "BGRX")

        row = self.width * self.bytes_per_pixel
        if self.stride == row:
            return payload
        padding = b"\x00" * (self.stride - row)
        out = bytearray()
        for y in range(self.height):
            out += payload[y * row:(y + 1) * row]
            out += padding
        return bytes(out)

    @staticmethod
    def rotate(image, rotation):
        rotation = int(rotation or 0) % 360
        if rotation == 90:
            return image.rotate(-90, expand=True)
        if rotation == 180:
            return image.rotate(180, expand=True)
        if rotation == 270:
            return image.rotate(90, expand=True)
        return image

    @staticmethod
    def transform_rect(rect, rotation, logical_size):
        """Map a logical rect onto the rotated physical panel."""
        rotation = int(rotation or 0) % 360
        if rotation == 0:
            return rect
        lw, lh = logical_size
        x0, y0, x1, y1 = rect
        points = [(x0, y0), (x1, y0), (x0, y1), (x1, y1)]
        mapped = []
        for x, y in points:
            if rotation == 90:
                mapped.append((lh - y, x))
            elif rotation == 180:
                mapped.append((lw - x, lh - y))
            else:                                   # 270
                mapped.append((y, lw - x))
        xs = [p[0] for p in mapped]
        ys = [p[1] for p in mapped]
        return (min(xs), min(ys), max(xs), max(ys))

    def _write_at(self, data, offset):
        exists = os.path.exists(self.device)
        if not exists and self.device.startswith("/dev/"):
            # Never invent a device node: a missing /dev/fb0 means the kernel
            # has no fbdev emulation, and creating a regular file there hides
            # the failure (and fills /dev with 8 MB of pixels).
            raise FileNotFoundError(
                "%s does not exist; enable fbdev or set MUSALLA_FB to a file" % self.device)
        mode = "r+b" if exists else "wb"
        with open(self.device, mode) as fh:
            if offset:
                fh.seek(offset)
            fh.write(data)

    # -------------------------------------------------------------------- write

    def write_full(self, image, rotation=0):
        rotated = self.rotate(image, rotation)
        if rotated.size != (self.width, self.height):
            rotated = rotated.resize((self.width, self.height))
        self._write_at(self.encode(rotated), 0)
        self._unblank()

    def write_band(self, image, rect, rotation=0, logical_size=None):
        """Write one rectangle, e.g. the 1 Hz countdown/clock strip.

        `image` is the strip itself and `rect` is where it belongs on the
        logical screen; the strip is rotated with the frame and its rows are
        written at the transformed origin. (Cropping the strip with screen
        coordinates returns an empty image, which is how the band once came
        out black.)
        """
        logical_size = logical_size or image.size
        rotated = self.rotate(image, rotation)
        x0, y0, x1, y1 = self.transform_rect(rect, rotation, logical_size)

        # A panel whose framebuffer is not the layout's canvas (a 1024x600 or
        # 800x600 panel, or a TV the layout was scaled onto) needs the strip
        # moved by the same factor as the full frame, or the 1 Hz band lands
        # somewhere else on the glass.
        rw, rh = ((logical_size[1], logical_size[0]) if int(rotation or 0) % 180
                  else logical_size)
        sx, sy = self.width / float(rw), self.height / float(rh)
        if (sx, sy) != (1.0, 1.0):
            x0, y0, x1, y1 = (int(round(x0 * sx)), int(round(y0 * sy)),
                              int(round(x1 * sx)), int(round(y1 * sy)))

        x0, y0 = max(0, x0), max(0, y0)
        x1 = min(self.width, x1)
        y1 = min(self.height, y1)
        width = x1 - x0
        height = y1 - y0
        if width <= 0 or height <= 0:
            return
        if rotated.size != (width, height):
            rotated = rotated.resize((width, height))

        payload = self.encode_region(rotated, width)
        row_bytes = width * self.bytes_per_pixel
        for row in range(height):
            offset = (y0 + row) * self.stride + x0 * self.bytes_per_pixel
            self._write_at(payload[row * row_bytes:(row + 1) * row_bytes], offset)

    def encode_region(self, image, width):
        if self.bpp == 16:
            return image.convert("RGB").tobytes("raw", "BGR;16")
        return image.convert("RGB").tobytes("raw", "BGRX")

    def _unblank(self):
        if not self.is_sysfs:
            return
        for knob, value in (("/sys/class/graphics/fb0/blank", "0"),
                            ("/sys/class/graphics/fbcon/cursor_blink", "0")):
            try:
                with open(knob, "w") as fh:
                    fh.write(value)
            except OSError:
                pass

    def blank(self):
        """Power down the panel while staying alive (power-save mode)."""
        if not self.is_sysfs:
            return
        try:
            with open("/sys/class/graphics/fb0/blank", "w") as fh:
                fh.write("4")                        # FB_BLANK_POWERDOWN
        except OSError:
            pass

    def unblank(self):
        if not self.is_sysfs:
            return
        try:
            with open("/sys/class/graphics/fb0/blank", "w") as fh:
                fh.write("0")
        except OSError:
            pass


class FileSink:
    """PNG sink for `--out`, demos and the VM tests."""

    def __init__(self, path):
        self.path = path
        self.width = 0
        self.height = 0

    def write_full(self, image, rotation=0):
        image = Framebuffer.rotate(image, rotation)
        self.path_out = self.path
        image.convert("RGB").save(self.path)

    def write_band(self, image, rect, rotation=0, logical_size=None):
        return

    def blank(self):
        return

    def unblank(self):
        return


def sink_for(path=None):
    if path:
        return FileSink(path)
    return Framebuffer()

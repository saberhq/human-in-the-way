"""Draws the kit's icon: three lines, the first with a dot before it, at each size the plugin and the dashboard use.

Usage: python3 -I tools/make_icon.py
Writes .claude-plugin/icon.png (512 by 512) and, in the dashboard's static folder, icon.svg, icon-32.png and
icon-180.png. Standard library only; the same bytes on every run.
"""
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BOX = 512  # the drawing's own units, each way

GROUND = (27, 31, 42)
LINE = (236, 232, 222)
DOT = (236, 122, 144)  # the default accent, carmine, as the dark theme draws it on a dark ground

CORNER = 104
BARS = ((176, 190, 392), (176, 256, 336), (176, 322, 364))  # left, centre height, right
HALF = 15  # half a bar's thickness
DOT_AT = (132, 190, 19)  # centre, centre, radius

# Each picture: its size in pixels, and the samples per pixel each way (more where the pixels are few).
SIZES = {512: 3, 180: 6, 32: 12}


def _in_round_rect(x, y, left, top, right, bottom, radius):
    if not (left <= x <= right and top <= y <= bottom):
        return False
    cx = min(max(x, left + radius), right - radius)
    cy = min(max(y, top + radius), bottom - radius)
    return (x - cx) ** 2 + (y - cy) ** 2 <= radius ** 2


def _sample(x, y):
    """The colour at one point of the drawing, or None outside the icon's rounded square."""
    if not _in_round_rect(x, y, 0, 0, BOX, BOX, CORNER):
        return None
    dx, dy, r = DOT_AT
    if (x - dx) ** 2 + (y - dy) ** 2 <= r ** 2:
        return DOT
    for left, mid, right in BARS:
        if _in_round_rect(x, y, left, mid - HALF, right, mid + HALF, HALF):
            return LINE
    return GROUND


def pixels(size):
    rows = []
    scale = SIZES[size]
    step = 1.0 / scale
    unit = BOX / size
    for py in range(size):
        row = bytearray([0])  # the PNG filter byte: none
        for px in range(size):
            r = g = b = a = 0
            for sy in range(scale):
                for sx in range(scale):
                    colour = _sample((px + (sx + 0.5) * step) * unit, (py + (sy + 0.5) * step) * unit)
                    if colour is not None:
                        r += colour[0]
                        g += colour[1]
                        b += colour[2]
                        a += 1
            if a:
                row += bytes((r // a, g // a, b // a, a * 255 // (scale * scale)))
            else:
                row += b"\x00\x00\x00\x00"
        rows.append(bytes(row))
    return b"".join(rows)


def _chunk(kind, body):
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)


def png(size=BOX):
    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", header)
        + _chunk(b"IDAT", zlib.compress(pixels(size), 9))
        + _chunk(b"IEND", b"")
    )


def _hex(colour):
    return "#%02X%02X%02X" % colour


def svg():
    """The same drawing as vector text."""
    bars = "".join('<rect x="%d" y="%d" width="%d" height="%d" rx="%d"/>' % (left, mid - HALF, right - left, 2 * HALF,
                                                                            HALF)
                   for left, mid, right in BARS)
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {b} {b}"><rect width="{b}" height="{b}" rx="{c}" '
            'fill="{g}"/><circle cx="{dx}" cy="{dy}" r="{r}" fill="{d}"/><g fill="{l}">{bars}</g></svg>\n').format(
        b=BOX, c=CORNER, g=_hex(GROUND), dx=DOT_AT[0], dy=DOT_AT[1], r=DOT_AT[2], d=_hex(DOT), l=_hex(LINE), bars=bars)


def static_folder():
    """The dashboard's static folder, found without naming the package."""
    found = sorted((ROOT / "lib").glob("*/dashboard/static"))
    if len(found) != 1:
        raise SystemExit("expected one dashboard static folder under lib/, found %d" % len(found))
    return found[0]


def outputs():
    """Each file this tool writes, and its bytes."""
    static = static_folder()
    return [
        (ROOT / ".claude-plugin" / "icon.png", png(512)),
        (static / "icon.svg", svg().encode("utf-8")),
        (static / "icon-32.png", png(32)),
        (static / "icon-180.png", png(180)),
    ]


if __name__ == "__main__":
    for target, data in outputs():
        target.write_bytes(data)
        print("wrote %s (%d bytes)" % (target.relative_to(ROOT), len(data)))

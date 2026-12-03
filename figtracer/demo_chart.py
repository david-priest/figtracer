"""A bar chart drawn to PNG with the standard library only, for `figtracer demo`.

The demo has to run on a fresh install with no plotting library, no Chrome and no poppler,
and `figsync sync` turns an SVG or PDF render into the note's PNG with one of those. A PNG
render it only copies. So the demo's notebook draws its chart with this: an object with the
`savefig(path)` method `figtracer.savefig()` calls on a matplotlib figure, writing a PNG.
It is a stand-in for matplotlib in the demo, not a plotting library; text is set in a 5x7
pixel font, and a character it does not have is drawn as `?`.
"""
from __future__ import annotations

import struct
import zlib

# 5x7 glyphs, one row per byte (bit 4 = leftmost column), as 14 hex digits.
_FONT = {
    " ": "00000000000000", "!": "04040404000004", "%": "18190204081303", "'": "0C040800000000",
    "(": "02040808080402", ")": "08040202020408", "+": "0004041F040400", ",": "000000000C0408",
    "-": "0000001F000000", ".": "00000000000C0C", "/": "00010204081000", ":": "000C0C000C0C00",
    "=": "00001F001F0000", "?": "0E110102040004", "_": "0000000000001F", "0": "0E11131519110E",
    "1": "040C040404040E", "2": "0E11010204081F", "3": "1F02040201110E", "4": "02060A121F0202",
    "5": "1F101E0101110E", "6": "0608101E11110E", "7": "1F010204080808", "8": "0E11110E11110E",
    "9": "0E11110F01020C", "A": "0E1111111F1111", "B": "1E11111E11111E", "C": "0E11101010110E",
    "D": "1C12111111121C", "E": "1F10101E10101F", "F": "1F10101E101010", "G": "0E11101711110F",
    "H": "1111111F111111", "I": "0E04040404040E", "J": "0702020202120C", "K": "11121418141211",
    "L": "1010101010101F", "M": "111B1515111111", "N": "11111915131111", "O": "0E11111111110E",
    "P": "1E11111E101010", "Q": "0E11111115120D", "R": "1E11111E141211", "S": "0F10100E01011E",
    "T": "1F040404040404", "U": "1111111111110E", "V": "11111111110A04", "W": "1111111515150A",
    "X": "11110A040A1111", "Y": "1111110A040404", "Z": "1F01020408101F", "a": "00000E010F110F",
    "b": "1010161911111E", "c": "00000E1010110E", "d": "01010D1311110F", "e": "00000E111F100E",
    "f": "0609081C080808", "g": "000F11110F010E", "h": "10101619111111", "i": "04000C0404040E",
    "j": "0200060202120C", "k": "10101214181412", "l": "0C04040404040E", "m": "00001A15151111",
    "n": "00001619111111", "o": "00000E1111110E", "p": "00001E111E1010", "q": "00000D130F0101",
    "r": "00001619101010", "s": "00000E100E011E", "t": "08081C08080906", "u": "0000111111130D",
    "v": "00001111110A04", "w": "0000111115150A", "x": "0000110A040A11", "y": "000011110F010E",
    "z": "00001F0204081F",
}


def _glyph(ch: str) -> list[int]:
    code = _FONT.get(ch, _FONT["?"])
    return [int(code[i:i + 2], 16) for i in range(0, 14, 2)]


def _rgb(colour: str) -> tuple[int, int, int]:
    c = colour.lstrip("#")
    if len(c) != 6:
        raise ValueError(f"colour must be #rrggbb, not {colour!r}")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


class _Canvas:
    def __init__(self, width: int, height: int, background=(255, 255, 255)):
        self.width, self.height = width, height
        self.px = [bytearray(bytes(background) * width) for _ in range(height)]

    def rect(self, x0, y0, x1, y1, rgb):
        x0, x1 = max(0, int(x0)), min(self.width, int(x1))
        y0, y1 = max(0, int(y0)), min(self.height, int(y1))
        if x1 <= x0:
            return
        span = bytes(rgb) * (x1 - x0)
        for y in range(y0, y1):
            self.px[y][3 * x0:3 * x1] = span

    def text_width(self, text: str, scale: int) -> int:
        return len(text) * 6 * scale - scale if text else 0

    def text(self, x, y, text: str, scale: int, rgb):
        """Draw `text` with its top-left corner at (x, y)."""
        for k, ch in enumerate(text):
            gx = int(x) + k * 6 * scale
            for row, bits in enumerate(_glyph(ch)):
                for col in range(5):
                    if bits & (0x10 >> col):
                        self.rect(gx + col * scale, int(y) + row * scale,
                                  gx + (col + 1) * scale, int(y) + (row + 1) * scale, rgb)

    def centred_text(self, cx, y, text: str, scale: int, rgb):
        self.text(cx - self.text_width(text, scale) / 2, y, text, scale, rgb)

    def png(self) -> bytes:
        def chunk(kind: bytes, data: bytes) -> bytes:
            return (struct.pack(">I", len(data)) + kind + data
                    + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))
        raw = b"".join(b"\x00" + bytes(row) for row in self.px)
        header = struct.pack(">IIBBBBB", self.width, self.height, 8, 2, 0, 0, 0)
        return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
                + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


class BarChart:
    """A bar chart of {label: value}, saved as PNG by `savefig(path)`."""

    width_px, height_px, dpi = 1200, 640, 200

    def __init__(self, values: dict, color: str = "#2563eb", title: str = ""):
        self.values = dict(values)
        self.color = color
        self.title = title

    def get_size_inches(self):
        return (self.width_px / self.dpi, self.height_px / self.dpi)

    def savefig(self, path, **_kwargs):
        with open(path, "wb") as fh:
            fh.write(self.draw().png())

    def draw(self) -> _Canvas:
        ink, grey = (23, 32, 51), (90, 100, 120)
        bar = _rgb(self.color)
        c = _Canvas(self.width_px, self.height_px)
        c.text(48, 36, self.title, 4, ink)
        left, right, top, base = 80, self.width_px - 60, 150, self.height_px - 90
        c.rect(left, base, right, base + 4, grey)
        n = max(1, len(self.values))
        gap = 48
        bar_w = (right - left - gap * (n + 1)) / n
        peak = max([v for v in self.values.values()] + [0]) or 1
        for k, (label, value) in enumerate(self.values.items()):
            x0 = left + gap + k * (bar_w + gap)
            h = (base - top) * max(value, 0) / peak
            c.rect(x0, base - h, x0 + bar_w, base, bar)
            c.centred_text(x0 + bar_w / 2, base - h - 40, f"{value:g}", 4, ink)
            c.centred_text(x0 + bar_w / 2, base + 24, str(label), 3, grey)
        return c

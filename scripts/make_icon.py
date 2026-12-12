"""Erzeugt Icon und Logo der App: `addon/device_manager/icon.png` und `logo.png` (ohne Fremdpakete).

Motiv „Verteilerkasten“ wie die Oberfläche: Gehäuse in Signalblau, darin Geräte-Module auf einer
Hutschiene mit Status-LED (eine davon gelb = neues Gerät). Icon quadratisch mit drei Modulen,
Logo im Querformat 5:2 (App-Store-Empfehlung 250×100, hier doppelt für hochauflösende Bildschirme)
mit neun Modulen.

Aufruf:
    python scripts/make_icon.py
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADDON = ROOT / "addon" / "device_manager"
SAMPLES = 4  # Supersampling je Achse für weiche Kanten

Color = tuple[int, int, int]
SIGNAL: Color = (31, 95, 175)
RAIL: Color = (20, 60, 112)
MODULE: Color = (247, 248, 245)
SLOT: Color = (197, 202, 195)
LED_OK: Color = (46, 158, 79)
LED_NEW: Color = (201, 130, 4)


def _rounded_rect(x: float, y: float, box: tuple[float, float, float, float], r: float) -> bool:
    x0, y0, x1, y1 = box
    if not (x0 <= x <= x1 and y0 <= y <= y1):
        return False
    cx = min(max(x, x0 + r), x1 - r)
    cy = min(max(y, y0 + r), y1 - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def _circle(x: float, y: float, cx: float, cy: float, r: float) -> bool:
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def _shapes(width: int, leds: tuple[Color, ...]) -> list[tuple[str, tuple, Color]]:
    """Formen in Zeichenreihenfolge (Einheiten: 256 hoch, `width` breit, Module mittig)."""
    shapes: list[tuple[str, tuple, Color]] = [
        ("rect", ((8, 8, width - 8, 248), 44), SIGNAL),  # Gehäuse
        ("rect", ((28, 122, width - 28, 142), 4), RAIL),  # Hutschiene
    ]
    start = (width - (len(leds) * 62 - 10)) / 2
    for i, led in enumerate(leds):
        x0 = start + i * 62
        shapes.append(("rect", ((x0, 58, x0 + 52, 206), 8), MODULE))  # Modul
        shapes.append(("rect", ((x0 + 12, 150, x0 + 40, 188), 4), SLOT))  # Klemmenfeld
        shapes.append(("circle", (x0 + 26, 88, 10), led))  # Status-LED
    return shapes


def render(width: int, leds: tuple[Color, ...], scale: float) -> bytes:
    shapes = _shapes(width, leds)
    step = 1 / SAMPLES
    w, h = round(width * scale), round(256 * scale)
    rows = []
    for py in range(h):
        row = bytearray([0])  # Filtertyp 0
        for px in range(w):
            r = g = b = a = 0.0
            for sy in range(SAMPLES):
                for sx in range(SAMPLES):
                    x = (px + (sx + 0.5) * step) / scale
                    y = (py + (sy + 0.5) * step) / scale
                    color = None
                    for kind, args, fill in shapes:
                        hit = _rounded_rect(x, y, *args) if kind == "rect" else _circle(x, y, *args)
                        if hit:
                            color = fill
                    if color:
                        r, g, b, a = r + color[0], g + color[1], b + color[2], a + 1
            n = SAMPLES * SAMPLES
            if a:
                row += bytes((round(r / a), round(g / a), round(b / a), round(255 * a / n)))
            else:
                row += bytes(4)
        rows.append(bytes(row))
    return _png(b"".join(rows), w, h)


def _png(raw: bytes, w: int, h: int) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)  # 8 Bit RGBA
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


if __name__ == "__main__":
    (ADDON / "icon.png").write_bytes(render(256, (LED_OK, LED_NEW, LED_OK), 1))  # 256×256
    (ADDON / "logo.png").write_bytes(render(640, (LED_OK,) * 5 + (LED_NEW,) + (LED_OK,) * 3, 500 / 640))  # 500×200
    print(f"Icon und Logo geschrieben: {ADDON}")

"""Draw the ARES orb icon (no image libraries needed) and save it as .ico and .png."""
from __future__ import annotations

import math
import random
import struct
import sys
import zlib
from pathlib import Path


def orb(size: int) -> bytes:
    """RGBA pixels of a glowing particle orb on a transparent background."""
    px = bytearray(size * size * 4)
    c, r = (size - 1) / 2, size * 0.42

    def blend(x: int, y: int, rgb, alpha: float) -> None:
        if not (0 <= x < size and 0 <= y < size) or alpha <= 0:
            return
        i = (y * size + x) * 4
        old_a = px[i + 3] / 255
        out_a = alpha + old_a * (1 - alpha)
        for k in range(3):
            old = px[i + k] / 255
            px[i + k] = round(255 * ((rgb[k] / 255) * alpha + old * old_a * (1 - alpha)) / out_a) if out_a else 0
        px[i + 3] = round(255 * out_a)

    # soft body: deep blue core fading to violet at the rim
    for y in range(size):
        for x in range(size):
            d = math.hypot(x - c, y - c) / r
            if d <= 1.08:
                edge = max(0.0, min(1.0, (1.08 - d) / 0.08))
                t = min(d, 1.0)
                rgb = (int(30 + 90 * t), int(44 + 40 * t), int(110 + 120 * t))
                blend(x, y, rgb, edge * (0.55 + 0.35 * t))
    # particles on a sphere, brighter towards the front
    rng = random.Random(7)
    count = 900 if size >= 128 else 160
    for i in range(count):
        yv = 1 - 2 * (i + 0.5) / count
        a = i * 2.399963229728653
        ring = math.sqrt(1 - yv * yv)
        x3, z3 = math.cos(a) * ring, math.sin(a) * ring
        if z3 < -0.2:
            continue
        sx, sy = c + x3 * r * 0.98, c + yv * r * 0.98
        glow = 0.35 + 0.65 * (z3 + 0.2) / 1.2
        warm = rng.random() < 0.55
        rgb = (255, 196, 120) if warm else (170, 200, 255)
        dot = max(1.0, size / 160)
        for dy in range(-2, 3):
            for dx in range(-2, 3):
                fall = math.hypot(dx, dy) / dot
                if fall < 1.6:
                    blend(int(sx + dx), int(sy + dy), rgb, glow * max(0.0, 1 - fall / 1.6))
    return bytes(px)


def png(size: int, rgba: bytes) -> bytes:
    rows = b"".join(b"\x00" + rgba[y * size * 4:(y + 1) * size * 4] for y in range(size))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))


def ico(images: list[tuple[int, bytes]]) -> bytes:
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries, blobs = b"", b""
    for size, data in images:
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
        blobs += data
    return header + entries + blobs


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent
    sizes = (16, 32, 48, 256)
    images = [(s, png(s, orb(s))) for s in sizes]
    (out / "ares.ico").write_bytes(ico(images))
    (out / "ares.png").write_bytes(images[-1][1])
    print("wrote", out / "ares.ico")


if __name__ == "__main__":
    main()

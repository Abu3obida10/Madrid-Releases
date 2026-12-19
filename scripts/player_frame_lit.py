#!/usr/bin/env python3
"""كم نسبة الصورة المضيانة في وسط فريم المشغل.

بيقرا PNG بلا أي مكتبة خارجية (zlib + unfilter)، وبيحسب نسبة البكسلات اللي
إضاءتها (luma) فوق 40 في وسط الشاشة (60% من العرض والطول). الرقم ده هو اللي
بيفرّق «فيه صورة» عن «سطح أسود».

الاستخدام:
    python3 scripts/player_frame_lit.py out/player-frame.png
بيطبع:
    PLAYER-FRAME lit=0.4123 size=1920x1080 path=out/player-frame.png
وبيرجع 1 لو النسبة ≤ 0.02 (سطح أسود).
"""
import struct
import sys
import zlib

THRESHOLD = 0.02
LUMA_MIN = 40


def read_png(path):
    data = open(path, "rb").read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise SystemExit("not a png: " + path)
    pos = 8
    width = height = depth = colour = None
    idat = bytearray()
    while pos < len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        kind = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            width, height, depth, colour = struct.unpack(">IIBB", body[:10])
        elif kind == b"IDAT":
            idat += body
        elif kind == b"IEND":
            break
    if depth != 8 or colour not in (2, 6):
        raise SystemExit("unsupported png: depth=%s colour=%s" % (depth, colour))
    channels = 4 if colour == 6 else 3
    raw = zlib.decompress(bytes(idat))
    stride = width * channels
    rows = []
    prev = bytearray(stride)
    at = 0
    for _ in range(height):
        filt = raw[at]
        at += 1
        line = bytearray(raw[at:at + stride])
        at += stride
        if filt == 1:
            for i in range(channels, stride):
                line[i] = (line[i] + line[i - channels]) & 0xFF
        elif filt == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif filt == 3:
            for i in range(stride):
                left = line[i - channels] if i >= channels else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif filt == 4:
            for i in range(stride):
                a = line[i - channels] if i >= channels else 0
                b = prev[i]
                c = prev[i - channels] if i >= channels else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 0xFF
        elif filt != 0:
            raise SystemExit("bad filter %d" % filt)
        rows.append(line)
        prev = line
    return width, height, channels, rows


def lit_fraction(width, height, channels, rows):
    x0, x1 = int(width * 0.2), int(width * 0.8)
    y0, y1 = int(height * 0.2), int(height * 0.8)
    lit = total = 0
    step = 4
    for y in range(y0, y1, step):
        line = rows[y]
        for x in range(x0, x1, step):
            i = x * channels
            r, g, b = line[i], line[i + 1], line[i + 2]
            luma = (r * 299 + g * 587 + b * 114) // 1000
            if luma > LUMA_MIN:
                lit += 1
            total += 1
    return 0.0 if total == 0 else lit / total


def main():
    if len(sys.argv) < 2:
        raise SystemExit("usage: player_frame_lit.py <png>")
    path = sys.argv[1]
    width, height, channels, rows = read_png(path)
    lit = lit_fraction(width, height, channels, rows)
    print("PLAYER-FRAME lit=%.4f size=%dx%d path=%s" % (lit, width, height, path))
    if lit <= THRESHOLD:
        print("PLAYER-FRAME reason=black_surface (lit %.4f <= %.2f)" % (lit, THRESHOLD))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

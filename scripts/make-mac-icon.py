"""Generate the DJAI application icon using only the Python standard library."""
from pathlib import Path
import struct
import zlib


def chunk(kind, data):
    return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))


def png(size):
    points = [(0.19, .52), (.31, .52), (.40, .32), (.51, .70), (.62, .24), (.72, .52), (.82, .52)]
    rows = bytearray()
    for y in range(size):
        rows.append(0)
        for x in range(size):
            px, py = (x + .5) / size, (y + .5) / size
            dx, dy = max(.22 - px, 0, px - .78), max(.22 - py, 0, py - .78)
            inside = dx * dx + dy * dy <= .18 ** 2
            ink = False
            if inside:
                for (ax, ay), (bx, by) in zip(points, points[1:]):
                    vx, vy = bx - ax, by - ay
                    t = max(0, min(1, ((px - ax) * vx + (py - ay) * vy) / (vx * vx + vy * vy)))
                    if (px - ax - t * vx) ** 2 + (py - ay - t * vy) ** 2 <= .022 ** 2:
                        ink = True
                        break
            rows.extend((24, 25, 28, 255) if ink else (242, 185, 107, 255) if inside else (0, 0, 0, 0))
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>2I5B', size, size, 8, 6, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(bytes(rows), 9)) + chunk(b'IEND', b'')


def main():
    target = Path(__file__).resolve().parent.parent / 'build' / 'DJAI.icns'
    target.parent.mkdir(exist_ok=True)
    content = bytearray()
    for kind, size in ((b'ic07', 128), (b'ic08', 256), (b'ic09', 512), (b'ic10', 1024)):
        data = png(size)
        content.extend(kind + struct.pack('>I', len(data) + 8) + data)
    target.write_bytes(b'icns' + struct.pack('>I', len(content) + 8) + content)
    print(target)


if __name__ == '__main__':
    main()

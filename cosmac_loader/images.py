"""Program images: Intel HEX, raw binary, and cosmac-color-life rom.json.

Every reader returns a list of (address, bytes) segments; `merge` sorts
them, joins neighbours and refuses overlaps between different files.
"""
import json
import os


def read_ihex(path):
    segs, base = [], 0
    with open(path) as f:
        for n, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            if not line.startswith(':'):
                raise SystemExit(f'{path}:{n}: not an Intel HEX record')
            raw = bytes.fromhex(line[1:])
            if sum(raw) & 0xFF:
                raise SystemExit(f'{path}:{n}: bad checksum')
            count, addr, rtype, data = raw[0], (raw[1] << 8) | raw[2], raw[3], raw[4:4 + raw[0]]
            if len(data) != count:
                raise SystemExit(f'{path}:{n}: short record')
            if rtype == 0:
                a = base + addr
                if a + count > 0x10000:
                    raise SystemExit(f'{path}:{n}: beyond 64 KB')
                segs.append((a, bytes(data)))
            elif rtype == 1:
                break
            elif rtype == 2:
                base = ((data[0] << 8) | data[1]) << 4
            elif rtype == 4:
                base = ((data[0] << 8) | data[1]) << 16
            # 03/05 (start address) are ignored: use --run
    return segs


def write_ihex(segments, path=None):
    lines = []
    for addr, data in segments:
        for off in range(0, len(data), 16):
            chunk = data[off:off + 16]
            a = addr + off
            rec = bytes([len(chunk), a >> 8, a & 0xFF, 0]) + chunk
            lines.append(':' + rec.hex().upper() + f'{(-sum(rec)) & 0xFF:02X}')
    lines.append(':00000001FF')
    text = '\n'.join(lines) + '\n'
    if path:
        with open(path, 'w') as f:
            f.write(text)
    return text


def read_bin(path, org=0):
    with open(path, 'rb') as f:
        data = f.read()
    if org + len(data) > 0x10000:
        raise SystemExit(f'{path}: {len(data)} bytes at {org:04X} runs past FFFF')
    return [(org, data)]


def read_color_life_json(path):
    """rom.json from cosmac-color-life's assembler: a 2 KB ROM padded with FF.
    Loads from 0000 up to the last byte that is not FF."""
    with open(path) as f:
        rom = json.load(f)['rom']
    top = len(rom)
    while top and rom[top - 1] == 0xFF:
        top -= 1
    return [(0, bytes(rom[:top]))]


def read_image(spec):
    """PATH, PATH@ORG (binary at a hex address) or a .hex/.ihx/.json file."""
    path, _, org = spec.partition('@')
    ext = os.path.splitext(path)[1].lower()
    if not os.path.exists(path):
        raise SystemExit(f'{path}: no such file')
    if org:
        return read_bin(path, int(org, 16))
    if ext in ('.hex', '.ihx', '.ihex'):
        return read_ihex(path)
    if ext == '.json':
        return read_color_life_json(path)
    if ext in ('.bin', '.rom', '.img'):
        return read_bin(path, 0)
    raise SystemExit(f'{path}: unknown format (use .hex, .bin, rom.json, or FILE@ORG for binary)')


def merge(segment_lists):
    """Join segments from several files; adjacent ones become one."""
    tagged = sorted((a, d, i) for i, segs in enumerate(segment_lists) for a, d in segs if d)
    out = []
    for a, d, i in tagged:
        if out:
            pa, pd, pi = out[-1]
            if a < pa + len(pd):
                raise SystemExit(f'images overlap at {a:04X} (files {pi + 1} and {i + 1})'
                                 if pi != i else f'image {i + 1} overlaps itself at {a:04X}')
            if a == pa + len(pd):
                out[-1] = (pa, pd + d, pi)
                continue
        out.append((a, bytes(d), i))
    return [(a, d) for a, d, _ in out]

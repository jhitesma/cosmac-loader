"""Build the key-in page (GitHub Pages): the loader listings for every host,
plus a viewer for any program typed, pasted or opened in the browser.

    python3 -m cosmac_loader.site [OUT_DIR [FIRMWARE_HEX]]   # default build/site

site/index.html is the page; this fills in the loader data, assembled by the
same code as `cosmac-load keyin`, so the page cannot drift from the loader:
the listings, and byte templates of the bootstrap and stage 2 that the page
fills in for any host and placement to load programs itself over Web Serial.
FIRMWARE_HEX, the bridge built for the ATmega328P (Uno, Nano), lets the page
flash it.  The scripts in site/ are copied beside the page.
"""
import dataclasses
import json
import os
import shutil
import sys

from . import core, link
from .asm1802 import assemble

SCRIPTS = ['program.js', 'loader.js', 'stk500.js']

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE_DIR = os.path.join(ROOT, 'site')
MARK = '__LOADER_DATA__'


def _listing(host, fname, syms):
    """[[addr, bytes, source], ...] with the file's own comment lines.

    The tool substitutes @CLK@/@DAT@ everywhere, comments included; comment
    lines are put back as written so the header still reads as documentation.
    """
    _, _, lst = assemble(core._src(fname, host, syms))
    rows = lst[len(syms):]                      # drop the injected SYM = n lines
    with open(os.path.join(core.LOADER_DIR, fname)) as f:
        orig = f.read().split('\n')
    out = []
    for i, (a, bs, raw) in enumerate(rows):
        if raw.lstrip().startswith(';') and i < len(orig):
            raw = orig[i]
        out.append([f'{a:04X}' if a is not None and bs else '',
                    ' '.join(f'{b:02X}' for b in bs), raw.rstrip()])
    while out and not out[-1][2].strip():
        out.pop()
    return out


SEL = {'hi': lambda v: v >> 8, 'lo': lambda v: v & 0xFF, 'id': lambda v: v}

# Values each parameter is assembled at to find the bytes it moves: base, then
# two more that differ from it in both bytes.
PARAM_VALUES = {
    'ORG': (0x7F00, 0x1234, 0x0222), 'DEST': (0x7F00, 0x1234, 0x0222),
    'LEN': (0x71, 0x22, 0x05), 'CLK': (2, 1, 4), 'DAT': (3, 4, 1),
}


def _assemble_bytes(fname, host, vals):
    h = dataclasses.replace(host, clock_ef=vals['CLK'], data_ef=vals['DAT'])
    syms = {k: v for k, v in vals.items() if k not in ('CLK', 'DAT')}
    out, _, _ = assemble(core._src(fname, h, syms))
    lo = min(out)
    return [out[a] for a in range(lo, max(out) + 1)]


def template(fname, params):
    """The loader file as a byte template the page fills in without an assembler.

    Each entry is a fixed byte, or [param, sel, k]: the byte is
    (sel(value of param) + k) & 0xFF, sel being 'hi', 'lo' or 'id'.  Found by
    assembling with each parameter moved on its own; tests/test_site.py checks
    the filled template against the assembler over a sweep of values."""
    host = core.load_host(core.host_names()[0])
    base = {p: PARAM_VALUES[p][0] for p in params}
    b0 = _assemble_bytes(fname, host, base)
    tpl = list(b0)
    for p in params:
        v0, v1, v2 = PARAM_VALUES[p]
        b1 = _assemble_bytes(fname, host, {**base, p: v1})
        b2 = _assemble_bytes(fname, host, {**base, p: v2})
        for i, (x0, x1, x2) in enumerate(zip(b0, b1, b2)):
            if x0 == x1 == x2:
                continue
            if isinstance(tpl[i], list):
                raise SystemExit(f'{fname}: byte {i} depends on {tpl[i][0]} and {p}')
            for sel, f in SEL.items():
                k = (x0 - f(v0)) & 0xFF
                if all((f(v) + k) & 0xFF == x for v, x in ((v1, x1), (v2, x2))):
                    tpl[i] = [p, sel, k]
                    break
            else:
                raise SystemExit(f'{fname}: byte {i} moves with {p} in no simple way')
    return tpl


def fill(tpl, vals):
    return bytes(b if isinstance(b, int) else (SEL[b[1]](vals[b[0]]) + b[2]) & 0xFF for b in tpl)


def web_data():
    """What the page needs to load programs itself, as `cosmac-load send` does."""
    hosts = {}
    for name in core.host_names():
        h = core.load_host(name)
        hosts[name] = {'name': h.name, 'title': h.title, 'clock_hz': h.clock_hz, 'ram': h.ram,
                       'entry': h.entry, 'clock_ef': h.clock_ef, 'data_ef': h.data_ef,
                       'q_led': h.q_led, 'keyin': h.keyin, 'wiring': h.wiring}
    return {
        'hosts': hosts,
        'stage2': template('stage2.asm', ['ORG', 'CLK', 'DAT']),
        'bootstrap': template('bootstrap.asm', ['DEST', 'LEN', 'CLK', 'DAT']),
        'boot_end': core.BOOT_END,
        'instr': {'phase': core.PHASE_INSTR, 'gap': core.GAP_INSTR, 'settle': core.SETTLE_INSTR},
        'protocol': link.PROTOCOL, 'chunk': link.CHUNK,
    }


def loader_data():
    data = {}
    for name in core.host_names():
        h = core.load_host(name)
        org = core.place_stage2(h, [])
        _, s2 = core.stage2(h, org)
        boot = core.bootstrap(h, org, len(s2))
        data[name] = {
            'title': h.title,
            'entry': h.entry,
            'clk': h.clock_ef,
            'dat': h.data_ef,
            'org': f'{org:04X}',
            'n': len(s2),
            'keyin': h.keyin,
            'bytes': boot.hex().upper(),
            'resident': f'C0{org:04X}',
            'boot': _listing(h, 'bootstrap.asm', {'DEST': org, 'LEN': len(s2)}),
            's2': _listing(h, 'stage2.asm', {'ORG': org}),
        }
    return data


def page_data(firmware_hex=None):
    fw = None
    if firmware_hex:
        with open(firmware_hex) as f:
            fw = {'hex': f.read(), 'protocol': link.PROTOCOL, 'mcu': 'ATmega328P'}
    return {'listings': loader_data(), 'web': web_data(), 'firmware': fw}


def build(out_dir, firmware_hex=None):
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(SITE_DIR, 'index.html')) as f:
        page = f.read()
    if page.count(MARK) != 1:
        raise SystemExit(f'site/index.html must hold {MARK} once')
    blob = json.dumps(page_data(firmware_hex), separators=(',', ':')).replace('</', '<\\/')
    with open(os.path.join(out_dir, 'index.html'), 'w') as f:
        f.write(page.replace(MARK, blob))
    for name in SCRIPTS:
        shutil.copy(os.path.join(SITE_DIR, name), out_dir)
    return out_dir


if __name__ == '__main__':
    args = sys.argv[1:]
    print(build(args[0] if args else os.path.join('build', 'site'), args[1] if len(args) > 1 else None))

"""Build the web page (GitHub Pages): key-in views of the loader and of any
program, wiring, and loading over Web Serial without the command line.

    python3 -m cosmac_loader.site [OUT_DIR [FIRMWARE_HEX]]   # default build/site

site/*.html are the pages; this writes the loader data they share, assembled by the
same code as `cosmac-load keyin`, so the page cannot drift from the loader:
byte templates of the bootstrap and stage 2 and their listings, which the
page fills in for any host, placement and pair of EF lines.  (The page has
no assembler; templates keep it to a few lines of JS.)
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

PAGES = ['index.html', 'program.html', 'load.html', 'bootstrap.html']
ASSETS = ['style.css', 'app.js', 'program.js', 'loader.js', 'stk500.js', 'readback.js',
          'img/elf-ii-arduino.webp']
DATA_JS = 'data.js'
DATA_PREFIX = 'window.LOADER_DATA = '

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE_DIR = os.path.join(ROOT, 'site')


def _listing(fname, syms):
    """[[offset, n, source], ...] for the page to fill in per host.

    offset is from the first byte of the file's image (None for lines with no
    bytes), so the page can take the bytes from the template it fills for the
    chosen placement and EF lines; the listing then always shows the bytes
    the cells show.  source is the line as written, @CLK@/@DAT@ included,
    because the header comments use those names as documentation; the page
    substitutes them on code only."""
    _, _, lst = assemble(core._src(fname, core.load_host(core.host_names()[0]), syms))
    rows = lst[len(syms):]                      # drop the injected SYM = n lines
    with open(os.path.join(core.LOADER_DIR, fname)) as f:
        orig = f.read().split('\n')
    base = min(a for a, bs, _ in rows if a is not None and bs)
    out = [[a - base if a is not None and bs else None, len(bs), orig[i].rstrip()]
           for i, (a, bs, _) in enumerate(rows)]
    while out and not out[-1][2].strip():
        out.pop()
    return out


SEL = {'hi': lambda v: v >> 8, 'lo': lambda v: v & 0xFF, 'id': lambda v: v}

# Values each parameter is assembled at to find the bytes it moves: base, then
# two more that differ from it in both bytes, so a byte that follows the high
# or the low half can't be mistaken for one that follows the other.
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
    # Raw profiles: the page fills @CLK@/@DAT@ in the wiring and notes itself,
    # after applying the EF lines the user picked.
    hosts = {name: core.read_profile(name) for name in core.host_names()}
    return {
        'hosts': hosts,
        'ef_pin': core.EF_PIN,
        'stage2': template('stage2.asm', ['ORG', 'CLK', 'DAT']),
        'bootstrap': template('bootstrap.asm', ['DEST', 'LEN', 'CLK', 'DAT']),
        'boot_end': core.BOOT_END,
        'instr': {'phase': core.PHASE_INSTR, 'gap': core.GAP_INSTR, 'settle': core.SETTLE_INSTR,
                  'blink': core.BLINK_INSTR},
        'protocol': link.PROTOCOL, 'chunk': link.CHUNK,
        # Placement-independent: any DEST/LEN/ORG gives the same rows.
        'listings': {'bootstrap': _listing('bootstrap.asm', {'DEST': 0x7F00, 'LEN': 1}),
                     'stage2': _listing('stage2.asm', {'ORG': 0x7F00})},
    }


def page_data(firmware_hex=None):
    fw = None
    if firmware_hex:
        with open(firmware_hex) as f:
            fw = {'hex': f.read(), 'protocol': link.PROTOCOL, 'mcu': 'ATmega328P'}
    return {'web': web_data(), 'firmware': fw}


def build(out_dir, firmware_hex=None):
    """Copy the pages and write data.js, the loader data every page shares (a
    script rather than JSON, so the pages also work opened from disk)."""
    os.makedirs(out_dir, exist_ok=True)
    for name in PAGES + ASSETS:
        os.makedirs(os.path.dirname(os.path.join(out_dir, name)), exist_ok=True)
        shutil.copy(os.path.join(SITE_DIR, name), os.path.join(out_dir, name))
    with open(os.path.join(out_dir, DATA_JS), 'w') as f:
        f.write(DATA_PREFIX + json.dumps(page_data(firmware_hex), separators=(',', ':')) + ';\n')
    return out_dir


if __name__ == '__main__':
    args = sys.argv[1:]
    print(build(args[0] if args else os.path.join('build', 'site'), args[1] if len(args) > 1 else None))

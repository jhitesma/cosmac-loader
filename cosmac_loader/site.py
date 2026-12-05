"""Build the key-in page (GitHub Pages): the loader listings for every host,
plus a viewer for any program typed, pasted or opened in the browser.

    python3 -m cosmac_loader.site [OUT_DIR]      # default build/site

site/index.html is the page; this fills in the loader data, assembled by the
same code as `cosmac-load keyin`, so the page cannot drift from the loader.
site/program.js (the parsers) is copied beside it.
"""
import json
import os
import shutil
import sys

from . import core
from .asm1802 import assemble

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


def build(out_dir):
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(SITE_DIR, 'index.html')) as f:
        page = f.read()
    if page.count(MARK) != 1:
        raise SystemExit(f'site/index.html must hold {MARK} once')
    blob = json.dumps(loader_data(), separators=(',', ':')).replace('</', '<\\/')
    with open(os.path.join(out_dir, 'index.html'), 'w') as f:
        f.write(page.replace(MARK, blob))
    shutil.copy(os.path.join(SITE_DIR, 'program.js'), out_dir)
    return out_dir


if __name__ == '__main__':
    print(build(sys.argv[1] if len(sys.argv) > 1 else os.path.join('build', 'site')))

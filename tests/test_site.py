"""The key-in page: its loader bytes are the tool's, and its readers agree with images.py."""
import dataclasses
import json
import os
import re
import shutil
import subprocess

import pytest

from conftest import ROOT
from cosmac_loader import asm1802, core, images, site

NODE = shutil.which('node')


@pytest.fixture(scope='module')
def built(tmp_path_factory):
    out = site.build(str(tmp_path_factory.mktemp('site')))
    pages = {}
    for name in site.PAGES:
        with open(os.path.join(out, name)) as f:
            pages[name] = f.read()
    with open(os.path.join(out, site.DATA_JS)) as f:
        js = f.read()
    assert js.startswith(site.DATA_PREFIX)
    return out, pages, json.loads(js[len(site.DATA_PREFIX):].rstrip().rstrip(';'))['web']


def test_site_is_built(built):
    out, pages, _ = built
    for name in site.ASSETS + [site.DATA_JS]:
        assert os.path.exists(os.path.join(out, name))
    for name, page in pages.items():
        assert '<link rel="stylesheet" href="style.css">' in page
        assert '<script src="app.js"></script>' in page
        for p in site.PAGES[1:]:
            assert f'href="{p}"' in page, (name, p)          # every page links to every other
    for name in site.PAGES[1:]:
        for js in ['data.js'] + [a for a in site.ASSETS if a.endswith('.js')]:
            assert f'<script src="{js}"></script>' in pages[name], (name, js)


def test_pages_only_use_ids_they_have(built):
    """app.js serves all pages; an id it needs on a page must be there."""
    _, pages, _ = built
    with open(os.path.join(ROOT, 'site', 'app.js')) as f:
        app = f.read()
    need = {
        'program.html': ['src', 'org', 'file', 'clear', 'errs', 'sum', 'segs', 'where', 'prev', 'next', 'sw', 'hosts',
                         'psteps', 'pstart', 'prun', 'pjump', 'pfix', 'pfixAt', 'pflags', 'pfixBox',
                         'rd', 'rdA', 'rdGap', 'rdL', 'reader', 'up', 'dn', 'theme'],
        'load.html': ['src', 'org', 'hosts', 'oRun', 'oRes', 'oSlow', 'oRam', 'oAt', 'oClk', 'planErr', 'plan',
                      'bootTxt', 'bootH', 'lsteps', 'connW', 'conn', 'bConnect', 'bPort', 'bFlash', 'fBoard',
                      'flashBox', 'fwInfo', 'noserial', 'bSend', 'prog', 'plab', 'log', 'theme'],
        'bootstrap.html': ['hosts', 'ktitle', 'ksub', 'ksteps', 'kerr', 'keys', 'kres', 'wsub', 'wdia', 'wlist',
                           'wnotes', 'lboot', 's2sub', 'ls2', 'where', 'prev', 'next', 'sw', 'cm', 'rd', 'theme',
                           'kfix', 'kfixAt', 'kflags', 'kfixBox'],
        'index.html': ['theme'],
    }
    for name, ids in need.items():
        for i in ids:
            # ids shared by the two key-in pages are built as pre + 'fixAt' etc.
            assert f"'{i}'" in app or f"+'{i[1:]}'" in app, i
            assert f'id="{i}"' in pages[name], (name, i)


def test_firmware_is_embedded_when_given(tmp_path):
    hexfile = tmp_path / 'fw.hex'
    images.write_ihex([(0, b'\x0c\x94\x34\x00')], str(hexfile))
    data = site.page_data(str(hexfile))
    assert data['firmware']['hex'] == hexfile.read_text()
    assert data['firmware']['protocol'] == 1
    assert site.page_data()['firmware'] is None


def _code(line):
    return line.split(';')[0].rstrip()


@pytest.mark.parametrize('fname,which', [('bootstrap.asm', 'bootstrap'), ('stage2.asm', 'stage2')])
@pytest.mark.parametrize('clk,dat', [(2, 3), (1, 3), (4, 1)])
def test_listing_rows_cover_the_image_and_match_the_source(built, fname, which, clk, dat):
    """The page builds listings from these rows; each must take its own bytes
    of the filled image, in order, and its code must be the assembled code."""
    rows = built[2]['listings'][which]
    h = dataclasses.replace(core.load_host('avi-elf-ii'), clock_ef=clk, data_ef=dat)
    syms = {'DEST': 0x7F00, 'LEN': 113} if which == 'bootstrap' else {'ORG': 0x7F00}
    _, _, lst = asm1802.assemble(core._src(fname, h, syms))
    lst = lst[len(syms):]
    assert len(rows) <= len(lst)
    image = core.bootstrap(h, 0x7F00, 113) if which == 'bootstrap' else core.stage2(h, 0x7F00)[1]
    taken = b''
    for (off, n, raw), (a, bs, src) in zip(rows, lst):
        assert n == len(bs)
        if n:
            assert off == len(taken)
            taken += image[off:off + n]
        page_code = _code(raw).replace('@CLK@', str(clk)).replace('@DAT@', str(dat))
        assert page_code == _code(src)
    assert taken == image


def test_listing_keeps_header_comments(built):
    rows = built[2]['listings']['bootstrap']
    assert any('@CLK@ EF line used as the clock' in r[2] for r in rows)


def test_page_states_the_loader_sizes(built):
    """The overview quotes these; a loader change should update the words too."""
    page = built[1]['index.html']
    h = core.load_host('avi-elf-ii')
    assert f'{core.BOOT_END} bytes you key in' in page
    assert f'{core.stage2_size(h)} bytes the bootstrap receives' in page


@pytest.mark.skipif(not NODE, reason='no node')
def test_program_js_unit_tests():
    r = subprocess.run([NODE, os.path.join(ROOT, 'tests', 'site_program_test.js')],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.mark.skipif(not NODE, reason='no node')
def test_program_js_reads_hex_like_the_tool(tmp_path):
    hexfile = tmp_path / 'two.hex'
    images.write_ihex([(0x0000, bytes(range(40))), (0x7F00, b'\xC0\x00\x00')], str(hexfile))
    r = subprocess.run([NODE, os.path.join(ROOT, 'tests', 'site_program_test.js'), str(hexfile)],
                       capture_output=True, text=True)
    segs = json.loads(r.stdout.split('SEGS ', 1)[1])['segs']
    assert [(s['addr'], bytes(s['bytes'])) for s in segs] == images.merge([images.read_ihex(str(hexfile))])


# ---- the page's own loader (site/loader.js) ----------------------------------
def test_templates_match_the_assembler_over_a_sweep():
    w = site.web_data()
    n = len(w['stage2'])
    pairs = [(c, d) for c in range(1, 5) for d in range(1, 5) if c != d]
    for i, org in enumerate(list(range(0x0022, 0x0100 - n + 1, 7)) + [0x7F8F, 0x7F00, 0x1000, 0xFF8F]):
        clk, dat = pairs[i % len(pairs)]
        h = dataclasses.replace(core.load_host('avi-elf-ii'), clock_ef=clk, data_ef=dat)
        assert site.fill(w['stage2'], {'ORG': org, 'CLK': clk, 'DAT': dat}) == core.stage2(h, org)[1], hex(org)
        for ln in (1, n, 255):
            assert (site.fill(w['bootstrap'], {'DEST': org, 'LEN': ln, 'CLK': clk, 'DAT': dat})
                    == core.bootstrap(h, org, ln)), (hex(org), ln)


CASES = [
    dict(host='avi-elf-ii', segs=[(0, '7b30')], run=0),
    dict(host='avi-elf-ii', segs=[(0, bytes(range(256)).hex() * 7)], resident=True),
    dict(host='pe-elf', segs=[(0x22, '7b7a3022')]),
    dict(host='pe-elf', segs=[(0, '00' * 0x22), (0x40, 'c4')], run=0x40, slow=2),
    dict(host='membership-card', segs=[(0x100, 'ff' * 300)], ramTop=0x0FFF, clockHz=4000000),
    dict(host='membership-card', segs=[(0, '01')], clockEf=4, dataEf=3, at=0x2000),
    dict(host='avi-elf-ii', segs=[(0, 'aa'), (0x7000, 'bb' * 70)], at=0x0100, clockHz=1000000, slow=1.5),
    dict(host='avi-elf-ii', segs=[(0, '7b30')], clockEf=1, dataEf=3),
    dict(host='pe-elf', segs=[(0, '7b30')], dataEf=1),
    # failures, with the CLI's messages
    dict(host='pe-elf', segs=[(0x80, '00' * 32)]),
    dict(host='pe-elf', segs=[(0x200, '01')]),
    dict(host='avi-elf-ii', segs=[(0, '01')], at=0x7FF0),
    dict(host='avi-elf-ii', segs=[(0, '01')], at=0x0010),
    dict(host='avi-elf-ii', segs=[(0, '01')], at=0x9000),
    dict(host='avi-elf-ii', segs=[(0, '01')], clockEf=2, dataEf=2),
    dict(host='avi-elf-ii', segs=[]),
]


def expected(c):
    try:
        h = core.load_host(c['host'], clock_hz=c.get('clockHz'), ram_top=c.get('ramTop'),
                           clock_ef=c.get('clockEf'), data_ef=c.get('dataEf'))
        segs = [(a, bytes.fromhex(d)) for a, d in c['segs']]
        if not segs:
            raise SystemExit('nothing to load')
        core.check_program(h, segs)
        org = core.place_stage2(h, segs, c.get('at'))
        _, s2 = core.stage2(h, org)
        recs = core.records(segs, c.get('run'))
        tm = core.timing(h, c.get('slow', 1.0))
    except SystemExit as e:
        return {'error': str(e)}
    wire = recs if c.get('resident') else s2 + recs
    return {'wiring': h.wiring, 'notes': h.notes, 'org': org, 's2': s2.hex(), 'boot': core.bootstrap(h, org, len(s2)).hex(), 'recs': recs.hex(),
            'tm': [tm.phase_us, tm.gap_us, tm.settle_us], 'wire': wire.hex(),
            'timings': [[tm.phase_us, tm.gap_us]],
            'waits': [] if c.get('resident') else [max(1, -(-tm.settle_us // 1000))]}


@pytest.fixture(scope='module')
def web_json(tmp_path_factory):
    p = tmp_path_factory.mktemp('web') / 'web.json'
    p.write_text(json.dumps(site.web_data()))
    return str(p)


@pytest.mark.skipif(not NODE, reason='no node')
def test_loader_js_unit_tests(web_json):
    r = subprocess.run([NODE, os.path.join(ROOT, 'tests', 'site_loader_test.js'), web_json],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.mark.skipif(not NODE, reason='no node')
def test_loader_js_sends_what_the_tool_sends(web_json, tmp_path):
    cases = tmp_path / 'cases.json'
    cases.write_text(json.dumps(CASES))
    r = subprocess.run([NODE, os.path.join(ROOT, 'tests', 'site_loader_test.js'), web_json, str(cases)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    got = json.loads(r.stdout)
    for c, g in zip(CASES, got):
        assert g == expected(c), c
    assert sum('error' in g for g in got) == 7


@pytest.mark.skipif(not NODE, reason='no node')
def test_readback_js_unit_tests():
    r = subprocess.run([NODE, os.path.join(ROOT, 'tests', 'site_readback_test.js')],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr

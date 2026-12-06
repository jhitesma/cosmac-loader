"""The key-in page: its loader bytes are the tool's, and its readers agree with images.py."""
import dataclasses
import json
import os
import re
import shutil
import subprocess

import pytest

from conftest import ROOT
from cosmac_loader import core, images, site

NODE = shutil.which('node')


@pytest.fixture(scope='module')
def built(tmp_path_factory):
    out = site.build(str(tmp_path_factory.mktemp('site')))
    with open(os.path.join(out, 'index.html')) as f:
        page = f.read()
    m = re.search(r'<script id="loader-data" type="application/json">(.*?)</script>', page, re.S)
    return out, page, json.loads(m.group(1))['listings']


def test_site_is_built(built):
    out, page, _ = built
    assert site.MARK not in page
    for name in site.SCRIPTS:
        assert os.path.exists(os.path.join(out, name))
        assert f'<script src="{name}"></script>' in page


def test_firmware_is_embedded_when_given(tmp_path):
    hexfile = tmp_path / 'fw.hex'
    images.write_ihex([(0, b'\x0c\x94\x34\x00')], str(hexfile))
    data = site.page_data(str(hexfile))
    assert data['firmware']['hex'] == hexfile.read_text()
    assert data['firmware']['protocol'] == 1
    assert site.page_data()['firmware'] is None


@pytest.mark.parametrize('name', core.host_names())
def test_page_bytes_are_the_keyin_bytes(built, name):
    data = built[2][name]
    h = core.load_host(name)
    org = core.place_stage2(h, [])
    _, s2 = core.stage2(h, org)
    assert bytes.fromhex(data['bytes']) == core.bootstrap(h, org, len(s2))
    assert data['org'] == f'{org:04X}' and data['n'] == len(s2)
    # the listings carry the same bytes, in order
    listed = ''.join(b.replace(' ', '') for _, b, _ in data['boot'])
    assert listed == data['bytes']
    s2_listed = ''.join(b.replace(' ', '') for _, b, _ in data['s2'])
    assert bytes.fromhex(s2_listed) == s2
    assert data['resident'] == f'C0{org:04X}'


def test_listing_keeps_header_comments(built):
    rows = built[2]['avi-elf-ii']['boot']
    assert any('@CLK@ EF line used as the clock' in r[2] for r in rows)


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
    return {'org': org, 's2': s2.hex(), 'boot': core.bootstrap(h, org, len(s2)).hex(), 'recs': recs.hex(),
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

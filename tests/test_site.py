"""The key-in page: its loader bytes are the tool's, and its readers agree with images.py."""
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
    return out, page, json.loads(m.group(1))


def test_site_is_built(built):
    out, page, _ = built
    assert site.MARK not in page
    assert os.path.exists(os.path.join(out, 'program.js'))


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

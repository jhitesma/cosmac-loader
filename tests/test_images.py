import json

import pytest

from cosmac_loader import images


def test_ihex_round_trip(tmp_path):
    segs = [(0x0000, bytes(range(40))), (0x7F00, b'\x01\x02\x03')]
    p = tmp_path / 'x.hex'
    images.write_ihex(segs, str(p))
    assert images.merge([images.read_ihex(str(p))]) == segs


def test_ihex_bad_checksum(tmp_path):
    p = tmp_path / 'bad.hex'
    p.write_text(':0100000000FE\n:00000001FF\n')
    with pytest.raises(SystemExit):
        images.read_ihex(str(p))


def test_binary_at_origin(tmp_path):
    p = tmp_path / 'p.bin'
    p.write_bytes(b'\xAA\xBB')
    assert images.read_image(f'{p}@1234') == [(0x1234, b'\xAA\xBB')]


def test_color_life_json_trims_ff_padding(tmp_path):
    p = tmp_path / 'rom.json'
    p.write_text(json.dumps({'rom': [1, 2, 0xFF, 3] + [0xFF] * 100}))
    assert images.read_image(str(p)) == [(0, bytes([1, 2, 0xFF, 3]))]


def test_merge_joins_neighbours_and_refuses_overlap():
    assert images.merge([[(0, b'ab')], [(2, b'cd')]]) == [(0, b'abcd')]
    with pytest.raises(SystemExit):
        images.merge([[(0, b'abc')], [(2, b'x')]])

"""Assembly, placement and the record stream."""
import pytest

from cosmac_loader import core

HOSTS = core.host_names()


@pytest.mark.parametrize('name', HOSTS)
def test_bootstrap_is_34_bytes_and_ends_in_lbr_to_stage2(name):
    h = core.load_host(name)
    at = core.place_stage2(h, [])
    org, s2 = core.stage2(h, at)
    boot = core.bootstrap(h, org, len(s2))
    assert len(boot) == core.BOOT_END == 34
    assert boot[-3:] == bytes([0xC0, org >> 8, org & 0xFF])
    assert boot[7] == len(s2)


@pytest.mark.parametrize('name', HOSTS)
def test_stage2_fits_in_one_page_at_top_of_ram(name):
    h = core.load_host(name)
    org, s2 = core.stage2(h, core.place_stage2(h, []))
    assert org + len(s2) - 1 == h.ram_top
    assert org >> 8 == (org + len(s2) - 1) >> 8


def test_ef_lines_are_patched_in():
    h = core.load_host('avi-elf-ii', clock_ef=1, data_ef=4)
    boot = core.bootstrap(h, 0x7F00, 100)
    assert boot[12] == 0x34 and boot[14] == 0x3C and boot[18] == 0x3F   # B1, BN1, BN4


def test_overlap_with_stage2_is_refused():
    h = core.load_host('pe-elf')
    with pytest.raises(SystemExit):
        core.place_stage2(h, [(0, bytes(200))])


def test_same_ef_for_clock_and_data_is_refused():
    with pytest.raises(SystemExit):
        core.load_host('avi-elf-ii', clock_ef=3, data_ef=3)


def test_record_stream():
    r = core.records([(0x1234, b'\x01\x02\xff')], run=0x0000)
    assert r == bytes([1, 0x12, 0x34, 0, 3, 1, 2, 0xFF, 0x02, 2, 0, 0])
    assert core.records([(0, b'\x05')])[-1] == core.END


def test_long_segments_are_split():
    r = core.records([(0, bytes(0x10000))])
    assert r[:5] == bytes([1, 0, 0, 0xFF, 0xFF])

"""The default wire timing has at least a 2x margin at every clock."""
import pytest

from cosmac_loader import core
from cosmac_loader.simulate import simulate

SEGS = [(0, bytes((i * 37 + 11) & 0xFF for i in range(120))), (0x300, b'\x00\xff' * 30)]


@pytest.mark.parametrize('name', core.host_names())
@pytest.mark.parametrize('mhz', [1.0, 1.79, 3.58, 4.0])
def test_half_the_default_timing_still_loads(name, mhz):
    h = core.load_host(name, clock_hz=int(mhz * 1e6), ram_top=0x7FFF)
    r = simulate(h, SEGS, scale=0.5)
    assert r.ok, r.detail


def test_far_too_fast_fails():
    """Guards the margin test: it must be able to fail."""
    h = core.load_host('avi-elf-ii')
    r = simulate(h, SEGS, scale=0.15)
    assert not r.ok


def test_timing_scales_with_clock():
    slow = core.timing(core.load_host('avi-elf-ii', clock_hz=1_000_000))
    fast = core.timing(core.load_host('avi-elf-ii', clock_hz=4_000_000))
    assert slow.phase_us > 3 * fast.phase_us

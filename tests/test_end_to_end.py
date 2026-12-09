"""Whole loads in the simulator: bootstrap keyed at 0000, real wire timing."""
import random

import pytest

from cosmac_loader import core
from cosmac_loader.simulate import simulate

HOSTS = core.host_names()


def program(h, rnd, room):
    """A few random segments that stay below `room`."""
    segs, a = [], 0
    while a < room - 8:
        n = min(rnd.randint(1, 600), room - a)
        segs.append((a, bytes(rnd.randrange(256) for _ in range(n))))
        a += n + rnd.randint(0, 40)
    return segs


@pytest.mark.parametrize('name', HOSTS)
def test_load_and_q_on(name):
    h = core.load_host(name)
    room = core.place_stage2(h, [])
    segs = program(h, random.Random(name), min(room, 1500))
    r = simulate(h, segs)
    assert r.ok, r.detail
    assert r.status == 'q-on'


@pytest.mark.parametrize('name', HOSTS)
def test_load_and_run(name):
    h = core.load_host(name)
    segs = [(0, bytes([0x7B, 0x30, 0x01]))]     # SEQ; BR 0001
    r = simulate(h, segs, run=0)
    assert r.ok, r.detail


@pytest.mark.parametrize('name', HOSTS)
def test_resident_stage2(name):
    h = core.load_host(name)
    r = simulate(h, [(0x10, b'hello')], resident=True)
    assert r.ok, r.detail


@pytest.mark.parametrize('flip', [5, 20, 45])     # first data byte, another, the checksum
def test_checksum_error_blinks_and_never_runs(flip):
    h = core.load_host('avi-elf-ii')
    segs = [(0x100, bytes(range(40)))]
    r = simulate(h, segs, corrupt=flip)
    assert not r.ok and r.status == 'blink'
    r = simulate(h, segs, run=0x100, corrupt=flip)
    assert not r.ok and r.status == 'blink'


def test_memory_left_alone_outside_the_program():
    h = core.load_host('avi-elf-ii')
    r = simulate(h, [(0x200, b'\x11' * 10)], mem_init=0x5A)
    assert r.ok
    assert r.cpu.mem[0x1FF] == 0x5A and r.cpu.mem[0x20A] == 0x5A


def test_whole_pe_elf_page_below_stage2():
    h = core.load_host('pe-elf')
    room = core.place_stage2(h, [])
    r = simulate(h, [(0, bytes((i * 7) & 0xFF for i in range(room)))], run=0)
    assert r.ok, r.detail


def test_stage2_placed_by_hand():
    h = core.load_host('avi-elf-ii')
    r = simulate(h, [(0, bytes(300))], stage2_at=0x4000)
    assert r.ok and r.stage2_at == 0x4000


def test_blink_interval_is_what_the_tools_allow_for():
    """cli and the page watch Q for core.q_watch_s, which assumes BLINK_INSTR."""
    h = core.load_host('avi-elf-ii')
    r = simulate(h, [(0x100, bytes(range(40)))], corrupt=5)
    ts = [t for t, _ in r.cpu.q_log if t >= r.t_send_end_us]
    gaps = [b - a for a, b in zip(ts, ts[1:])][1:]      # the first starts from wherever R4 was
    instr_us = 16e6 / h.clock_hz
    assert len(gaps) >= 2
    for g in gaps:
        assert abs(g - core.BLINK_INSTR * instr_us) < 4 * instr_us
    assert core.q_watch_s(h) > 1.5 * core.BLINK_INSTR * instr_us / 1e6

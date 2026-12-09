"""Hosts, loader assembly, record stream, timing and the bit waveform.

Everything that decides what goes over the wire lives here, so the CLI,
the simulator tests and the generated sketches all use the same code.
"""
import json
import math
import os
from dataclasses import dataclass, field

from .asm1802 import assemble

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOADER_DIR = os.path.join(ROOT, 'loader')
HOST_DIR = os.path.join(ROOT, 'hosts')

# The bootstrap is still running from 0000-0021 while stage 2 arrives, so
# nothing may be loaded below here until it has handed over.
BOOT_END = 0x0022

# Timing, in 1802 instruction times (16 clock periods).  The worst path the
# loader takes inside one clock phase is about 8 instructions; between bytes
# about 22 (store, checksum, count); after stage 2 arrives about 30
# (bootstrap exit, stage-2 setup).  The defaults are at least 2x those, and
# tests/test_timing.py proves the loader still works at half of them.
PHASE_INSTR = 20
GAP_INSTR = 60
SETTLE_INSTR = 200

# Instructions between Q toggles when stage 2 reports an error: its BLINK loop
# runs DEC/GLO/BNZ for 255 of every 256 counts and adds GHI/BNZ on the rest,
# then toggles.  tests/test_end_to_end.py measures it in the simulator.
BLINK_INSTR = 65536 * 3 + 256 * 2 + 3


def q_watch_s(host):
    """How long to sample Q after a load.  Shorter than one toggle and a
    blinking Q (a checksum error) can look steady (success), which happens
    at about 1 MHz with a fixed 3 s; two toggles is always enough."""
    return max(3.0, 2 * BLINK_INSTR * 16 / host.clock_hz)


# ---------------------------------------------------------------- hosts ----
@dataclass
class Host:
    name: str
    title: str
    clock_hz: int
    ram: list
    entry: str
    clock_ef: int
    data_ef: int
    q_led: bool = True
    wiring: list = field(default_factory=list)
    # Front-panel steps, kept apart so the web page can show them for keying
    # in any program, not only the bootstrap: into load mode at 0000, one
    # byte, run from 0000, and correcting a wrong byte.
    input_key: str = 'INPUT'
    protect_on: str = 'turn memory protect on'
    protect_off: str = 'turn memory protect off'
    load: list = field(default_factory=list)
    enter: list = field(default_factory=list)
    run: list = field(default_factory=list)
    fix: list = field(default_factory=list)
    notes: list = field(default_factory=list)

    @property
    def keyin(self):
        return self.load + self.enter + self.run + ['The bootstrap now waits for the Arduino.']

    @property
    def ram_top(self):
        return max(e for _, e in self.ram)

    def in_ram(self, start, end):
        return any(s <= start and end <= e for s, e in self.ram)


def host_names():
    return sorted(f[:-5] for f in os.listdir(HOST_DIR) if f.endswith('.json'))


# 1802 DIP pin of each /EF input, for wiring instructions that follow the
# lines actually chosen rather than the profile's defaults.
EF_PIN = {1: 24, 2: 23, 3: 22, 4: 21}


def read_profile(name):
    path = name if name.endswith('.json') else os.path.join(HOST_DIR, name + '.json')
    if not os.path.exists(path):
        raise SystemExit(f'unknown host {name!r}; known: {", ".join(host_names())}')
    with open(path) as f:
        return json.load(f)


def ef_text(line, clock_ef, data_ef):
    """Profile text with @CLK@/@DAT@ (and their pins) filled in, so the
    wiring and notes printed beside a bootstrap match the lines it uses."""
    return (line.replace('@CLKPIN@', str(EF_PIN[clock_ef])).replace('@DATPIN@', str(EF_PIN[data_ef]))
                .replace('@CLK@', str(clock_ef)).replace('@DAT@', str(data_ef)))


def load_host(name, clock_hz=None, ram_top=None, clock_ef=None, data_ef=None):
    h = Host(**read_profile(name))
    if clock_hz: h.clock_hz = clock_hz
    if ram_top is not None: h.ram = [[0, ram_top]]
    if clock_ef: h.clock_ef = clock_ef
    if data_ef: h.data_ef = data_ef
    # One line can't be both: the bootstrap would see every data 1 as a clock.
    if h.clock_ef == h.data_ef or not (1 <= h.clock_ef <= 4 and 1 <= h.data_ef <= 4):
        raise SystemExit('clock and data must be two different EF lines, 1-4')
    h.wiring = [ef_text(w, h.clock_ef, h.data_ef) for w in h.wiring]
    h.notes = [ef_text(n, h.clock_ef, h.data_ef) for n in h.notes]
    return h


# ------------------------------------------------------------ assembly ----
def _src(name, host, syms):
    with open(os.path.join(LOADER_DIR, name)) as f:
        src = f.read()
    src = src.replace('@CLK@', str(host.clock_ef)).replace('@DAT@', str(host.data_ef))
    head = ''.join(f'{k} = {v}\n' for k, v in syms.items())
    return head + src


def _image(out):
    lo, hi = min(out), max(out)
    return lo, bytes(out.get(a, 0) for a in range(lo, hi + 1))


def stage2_size(host):
    return len(stage2(host, 0x7F00)[1])


def stage2(host, org):
    """(org, bytes) of stage 2 assembled for `org`."""
    out, _, _ = assemble(_src('stage2.asm', host, {'ORG': org}))
    lo, data = _image(out)
    if (lo >> 8) != ((lo + len(data) - 1) >> 8):
        raise SystemExit(f'stage 2 at {org:04X} would cross a page; pick another --stage2-at')
    return lo, data


def bootstrap(host, dest, length):
    out, _, _ = assemble(_src('bootstrap.asm', host, {'DEST': dest, 'LEN': length}))
    lo, data = _image(out)
    assert lo == 0 and len(data) == BOOT_END
    return data


def place_stage2(host, segments, at=None):
    """Pick stage 2's address: the top of RAM, clear of the program.

    The top, because programs usually start at 0000 and grow up, and there
    stage 2 can survive a load (and a reset, with battery-backed RAM)."""
    size = stage2_size(host)
    if at is None:
        at = host.ram_top + 1 - size
    if at < BOOT_END:
        raise SystemExit(f'stage 2 ({size} bytes) at {at:04X} would overlap the bootstrap')
    end = at + size - 1
    if not host.in_ram(at, end):
        raise SystemExit(f'stage 2 at {at:04X}-{end:04X} is not in {host.name} RAM')
    for a, d in segments:
        if a <= end and at <= a + len(d) - 1:
            raise SystemExit(
                f'the program ({a:04X}-{a+len(d)-1:04X}) overlaps stage 2 at {at:04X}-{end:04X}; '
                f'use --stage2-at to move it or --ram-top if the host has more RAM')
    return at


# ------------------------------------------------------------- records ----
LOAD, RUN, END = 1, 2, 3


def records(segments, run=None):
    """The record stream stage 2 reads (see loader/stage2.asm)."""
    out = bytearray()
    for addr, data in segments:
        for off in range(0, len(data), 0xFFFF):
            chunk = data[off:off + 0xFFFF]
            a = addr + off
            out += bytes([LOAD, a >> 8, a & 0xFF, len(chunk) >> 8, len(chunk) & 0xFF])
            out += chunk
            out.append(sum(chunk) & 0xFF)
    if run is not None:
        out += bytes([RUN, run >> 8, run & 0xFF])
    else:
        out.append(END)
    return bytes(out)


def check_program(host, segments):
    for a, d in segments:
        if not host.in_ram(a, a + len(d) - 1):
            raise SystemExit(f'{a:04X}-{a+len(d)-1:04X} is outside {host.name} RAM '
                             f'({", ".join(f"{s:04X}-{e:04X}" for s, e in host.ram)}); try --ram-top')


# -------------------------------------------------------------- timing ----
@dataclass
class Timing:
    phase_us: int       # each half of a bit: clock released (data set up), clock asserted
    gap_us: int         # extra pause after each byte
    settle_us: int      # pause after stage 2, while it starts up

    def byte_us(self):
        return 16 * self.phase_us + self.gap_us

    def estimate_s(self, n_stage2, n_records):
        return ((n_stage2 + n_records) * self.byte_us() + self.settle_us) / 1e6


def timing(host, scale=1.0):
    instr_us = 16 * 1e6 / host.clock_hz
    f = lambda n: max(1, math.ceil(n * instr_us * scale))
    return Timing(f(PHASE_INSTR), f(GAP_INSTR), f(SETTLE_INSTR))


def waveform(data, tm, t0=0.0):
    """Line changes for `data`: list of (t_us, clock_asserted, data_asserted).

    The firmware does exactly this: per bit (MSB first) set data, wait a
    phase, assert clock, wait a phase, release clock; after each byte wait
    the gap.  A bit of 1 is the data line asserted (low)."""
    ev = []
    t = t0
    for b in data:
        for i in range(7, -1, -1):
            bit = bool((b >> i) & 1)
            ev.append((t, False, bit)); t += tm.phase_us
            ev.append((t, True, bit)); t += tm.phase_us
            ev.append((t, False, bit))
        t += tm.gap_us
    return ev, t

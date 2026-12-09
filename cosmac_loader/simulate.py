"""Run a whole load in the simulator, wire waveform included.

The bootstrap is put at 0000 as if keyed in, the CPU starts from reset,
and the EF lines follow the exact waveform the firmware would drive.
"""
import bisect
from dataclasses import dataclass

from . import core
from .sim1802 import CPU


@dataclass
class Result:
    ok: bool
    status: str          # 'ran', 'q-on', 'blink', 'stuck'
    detail: str
    cpu: CPU
    stage2_at: int
    t_send_end_us: float


class Lines:
    def __init__(self, events):
        self.t = [e[0] for e in events]
        self.ev = events

    def at(self, t):
        i = bisect.bisect_right(self.t, t) - 1
        if i < 0:
            return False, False
        return self.ev[i][1], self.ev[i][2]


def simulate(host, segments, run=None, stage2_at=None, scale=1.0,
             resident=False, mem_init=0x00, start_us=500.0, corrupt=None):
    """corrupt: index into the record stream whose byte is flipped on the wire."""
    tm = core.timing(host, scale)
    at = core.place_stage2(host, segments, stage2_at)
    org, s2 = core.stage2(host, at)
    recs = bytearray(core.records(segments, run))
    if corrupt is not None:
        recs[corrupt] ^= 0x01

    cpu = CPU(clock_hz=host.clock_hz)
    cpu.mem[:] = bytes([mem_init]) * len(cpu.mem)
    if resident:
        cpu.load(org, s2)
        cpu.load(0, bytes([0xC0, org >> 8, org & 0xFF]))
        ev, t = [(0.0, False, False)], start_us
    else:
        cpu.load(0, core.bootstrap(host, org, len(s2)))
        ev0, t = core.waveform(s2, tm, start_us)
        ev = [(0.0, False, False)] + ev0
        t += tm.settle_us
    ev1, t_end = core.waveform(recs, tm, t)
    ev += ev1
    lines = Lines(ev)

    def ef(n, t_us):
        clk, dat = lines.at(t_us)
        if n == host.clock_ef: return clk
        if n == host.data_ef: return dat
        return False
    cpu.ef = ef
    cpu.reset()

    if run is not None:
        # reset already has P = 0 and R0 = 0000, so `--run 0` would stop at
        # once without the time check
        why = cpu.run(until_us=t_end + 4.5 * 65536 * 5 * 16 * 1e6 / host.clock_hz, stop=lambda c: c.P == 0 and c.R[0] == run and c.t_us > start_us)
        got = why == 'stop'
        status = 'ran' if got else ('blink' if _blinking(cpu) else 'stuck')
        if got:
            bad = _compare(cpu, segments)
            return Result(not bad, status, bad or f'reached {run:04X} with P=0', cpu, org, t_end)
        return Result(False, status, f'did not reach {run:04X}', cpu, org, t_end)

    # stage 2 toggles Q at most every 65536 x 5 instructions of 16 clocks;
    # 4.5 of those is room for the 3 toggles _blinking looks for
    blink_us = 65536 * 5 * 16 * 1e6 / host.clock_hz
    cpu.run(until_us=t_end + 4.5 * blink_us)
    if cpu.Q == 1 and not _blinking(cpu, t_end):
        bad = _compare(cpu, segments)
        return Result(not bad, 'q-on', bad or 'Q on, memory matches', cpu, org, t_end)
    status = 'blink' if _blinking(cpu, t_end) else 'stuck'
    return Result(False, status, 'checksum error reported (Q blinking)' if status == 'blink'
                  else 'loader did not finish', cpu, org, t_end)


def _blinking(cpu, after=0.0):
    return sum(1 for t, _ in cpu.q_log if t >= after) >= 3


def _compare(cpu, segments):
    for a, d in segments:
        got = bytes(cpu.mem[a:a + len(d)])
        if got != d:
            i = next(k for k in range(len(d)) if got[k] != d[k])
            return f'memory differs at {a + i:04X}: {got[i]:02X} != {d[i]:02X}'
    return ''

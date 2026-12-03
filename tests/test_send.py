"""`cosmac-load send` against a fake bridge that speaks the firmware's protocol."""
import struct
import sys
import types

from conftest import ROOT
from cosmac_loader import cli, core, images


class FakeBridge:
    """Mimics firmware/cosmac_loader/cosmac_loader.ino over a fake serial port."""
    def __init__(self, port, baud, timeout):
        self.inbuf = bytearray()
        self.outbuf = bytearray()
        self.wire = bytearray()
        self.timing = None
        self.timeout = timeout
        FakeBridge.last = self

    def reset_input_buffer(self):
        self.outbuf.clear()

    def write(self, b):
        self.inbuf += b
        while self.inbuf:
            c = chr(self.inbuf[0])
            if c == 'I':
                self.outbuf += b'cosmac-loader 1\n'; del self.inbuf[:1]
            elif c == 'T' and len(self.inbuf) >= 5:
                self.timing = struct.unpack('<HH', self.inbuf[1:5]); del self.inbuf[:5]; self.outbuf += b'K'
            elif c == 'W' and len(self.inbuf) >= 3:
                del self.inbuf[:3]; self.outbuf += b'K'
            elif c == 'D' and len(self.inbuf) >= 2 and len(self.inbuf) >= 2 + self.inbuf[1]:
                n = self.inbuf[1]; assert 1 <= n <= 64
                self.wire += self.inbuf[2:2 + n]; del self.inbuf[:2 + n]; self.outbuf += b'K'
            elif c == 'Q':
                self.outbuf += b'0'; del self.inbuf[:1]     # Q wired, but low: no result
            else:
                break

    def _take(self, n):
        r = bytes(self.outbuf[:n]); del self.outbuf[:n]; return r

    def read(self, n):
        return self._take(n)

    def readline(self):
        i = self.outbuf.index(b'\n') + 1
        return self._take(i)

    def close(self):
        pass


def test_send_puts_stage2_then_records_on_the_wire(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, 'serial', types.SimpleNamespace(Serial=FakeBridge))
    monkeypatch.setattr('time.sleep', lambda s: None)
    monkeypatch.setattr('builtins.input', lambda prompt='': '')
    hexfile = f'{ROOT}/examples/qblink.hex'
    rc = cli.main(['send', '--host', 'avi-elf-ii', '--port', 'fake', hexfile])
    fb = FakeBridge.last
    h = core.load_host('avi-elf-ii')
    segs = images.read_ihex(hexfile)
    org, s2 = core.stage2(h, core.place_stage2(h, segs))
    assert bytes(fb.wire) == s2 + core.records(segs)
    tm = core.timing(h)
    assert fb.timing == (tm.phase_us, tm.gap_us)
    assert rc == 1                     # Q never came on in the fake: reported as a failure
    assert 'Q stayed off' in capsys.readouterr().out

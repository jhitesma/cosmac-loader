"""Talk to the bridge firmware (firmware/cosmac_loader) over USB serial.

Commands (one byte, then arguments; every command answers 'K' when done):
  I                  identify: answers a line "cosmac-loader N"
  T ph_lo ph_hi gp_lo gp_hi   set phase and gap, microseconds
  D n b0..b(n-1)     send n bytes (1-64) on the wire
  W ms_lo ms_hi      wait, lines idle
  Q                  answers '0' or '1': the level on the Q-sense pin
The sketch also answers E to a bad D, and has G (send the built-in
payload.h); the tool uses neither: see docs/PROTOCOL.md.
"""
import struct
import time

PROTOCOL = 1
CHUNK = 64          # the most one D command carries: the sketch's buffer


class Bridge:
    def __init__(self, port, baud=115200, boot_wait=2.0):
        try:
            import serial
        except ImportError:
            raise SystemExit('sending needs pyserial: pip install pyserial')
        self.s = serial.Serial(port, baud, timeout=5)
        time.sleep(boot_wait)          # opening the port resets most Arduinos
        self.s.reset_input_buffer()
        self.s.write(b'I')
        line = self.s.readline().decode(errors='replace').strip()
        if not line.startswith('cosmac-loader'):
            raise SystemExit(f'{port}: no cosmac-loader firmware answered (got {line!r})')
        self.version = int(line.split()[1])
        if self.version != PROTOCOL:
            raise SystemExit(f'firmware speaks protocol {self.version}, this tool {PROTOCOL}: reflash it')

    def _ok(self, timeout):
        self.s.timeout = timeout
        r = self.s.read(1)
        if r != b'K':
            raise SystemExit(f'bridge did not acknowledge (got {r!r})')

    def timing(self, tm):
        if tm.phase_us > 65535 or tm.gap_us > 65535:
            raise SystemExit('timing too slow for the bridge (max 65535 us)')
        self.s.write(b'T' + struct.pack('<HH', tm.phase_us, tm.gap_us))
        self._ok(2)

    def wait_ms(self, ms):
        self.s.write(b'W' + struct.pack('<H', ms))
        self._ok(ms / 1000 + 2)

    def send(self, data, tm, progress=None):
        for off in range(0, len(data), CHUNK):
            chunk = data[off:off + CHUNK]
            self.s.write(b'D' + bytes([len(chunk)]) + chunk)
            # K comes only once the chunk is on the wire: allow for that time
            self._ok(len(chunk) * tm.byte_us() / 1e6 + 2)
            if progress:
                progress(off + len(chunk), len(data))

    def q(self):
        self.s.write(b'Q')
        self.s.timeout = 2
        return self.s.read(1) == b'1'

    def close(self):
        self.s.close()

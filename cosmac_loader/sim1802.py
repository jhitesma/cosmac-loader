"""Cycle-counted CDP1802 instruction simulator.

Enough of the chip to check the loader against real timing: every 1802
instruction (no 1804/1805/1806 extensions), machine-cycle counts (2 per
instruction, 3 for long branches, long skips and NOP), Q, IE, the four EF
inputs and the N-line I/O instructions.  DMA and interrupts are not
modelled: the loader runs with nothing requesting either.

Time is in microseconds: one machine cycle is 8 clock periods.
"""


class Halted(Exception):
    pass


class CPU:
    def __init__(self, clock_hz=1_789_773, mem_size=0x10000, ef=None):
        self.clock_hz = clock_hz
        self.mem = bytearray(mem_size)
        self.ef = ef or (lambda n, t: False)   # ef(n, t_us) -> True when /EFn is low
        self.out = lambda port, value, t: None
        self.inp = lambda port, t: 0
        self.q_log = []                         # (t_us, q) every time Q changes
        self.reset()

    # ---- state ----------------------------------------------------------
    def reset(self):
        """As after /CLEAR: P = X = 0, R0 = 0, Q = 0, IE = 1."""
        self.R = [0] * 16
        self.P = self.X = 0
        self.D = 0
        self.DF = 0
        self.T = 0
        self.Q = 0
        self.IE = 1
        self.cycles = 0
        self.idle = False

    @property
    def t_us(self):
        return self.cycles * 8 * 1e6 / self.clock_hz

    @property
    def pc(self):
        return self.R[self.P]

    def load(self, addr, data):
        self.mem[addr:addr + len(data)] = bytes(data)

    def _rd(self, a):
        return self.mem[a & 0xFFFF] if (a & 0xFFFF) < len(self.mem) else 0xFF

    def _wr(self, a, v):
        a &= 0xFFFF
        if a < len(self.mem):
            self.mem[a] = v & 0xFF

    def _fetch(self):
        v = self._rd(self.R[self.P])
        self.R[self.P] = (self.R[self.P] + 1) & 0xFFFF
        return v

    def _setq(self, q):
        if q != self.Q:
            self.Q = q
            self.q_log.append((self.t_us, q))

    # ---- execution ------------------------------------------------------
    def step(self):
        """Run one instruction; returns its machine cycles."""
        if self.idle:
            self.cycles += 1          # IDL waits for DMA or an interrupt: neither comes
            raise Halted('IDL')
        t = self.t_us
        op = self._fetch()
        hi, n = op >> 4, op & 15
        R = self.R
        cyc = 2
        if hi == 0x0:
            if n == 0:
                self.idle = True
            else:
                self.D = self._rd(R[n])                       # LDN
        elif hi == 0x1:
            R[n] = (R[n] + 1) & 0xFFFF                         # INC
        elif hi == 0x2:
            R[n] = (R[n] - 1) & 0xFFFF                         # DEC
        elif hi == 0x3:
            cond = self._short_cond(n, t)
            target = self._rd(R[self.P])
            if cond is None:                                   # 38 SKP
                R[self.P] = (R[self.P] + 1) & 0xFFFF
            elif cond:
                R[self.P] = (R[self.P] & 0xFF00) | target
            else:
                R[self.P] = (R[self.P] + 1) & 0xFFFF
        elif hi == 0x4:
            self.D = self._rd(R[n]); R[n] = (R[n] + 1) & 0xFFFF   # LDA
        elif hi == 0x5:
            self._wr(R[n], self.D)                             # STR
        elif hi == 0x6:
            if n == 0:
                R[self.X] = (R[self.X] + 1) & 0xFFFF           # IRX
            elif n < 8:
                self.out(n, self._rd(R[self.X]), t)            # OUT n
                R[self.X] = (R[self.X] + 1) & 0xFFFF
            elif n == 8:
                raise ValueError(f'68 (1806 prefix) at {(R[self.P]-1)&0xFFFF:04X}')
            else:
                v = self.inp(n - 8, t) & 0xFF                  # INP n
                self._wr(R[self.X], v)
                self.D = v
        elif hi == 0x7:
            self._op7(n)
        elif hi == 0x8:
            self.D = R[n] & 0xFF                               # GLO
        elif hi == 0x9:
            self.D = R[n] >> 8                                 # GHI
        elif hi == 0xA:
            R[n] = (R[n] & 0xFF00) | self.D                    # PLO
        elif hi == 0xB:
            R[n] = (R[n] & 0x00FF) | (self.D << 8)             # PHI
        elif hi == 0xC:
            cyc = 3
            self._long(n)
        elif hi == 0xD:
            self.P = n                                         # SEP
        elif hi == 0xE:
            self.X = n                                         # SEX
        else:
            self._opF(n)
        self.cycles += cyc
        return cyc

    def _short_cond(self, n, t):
        c = n & 7
        if c == 0: r = True
        elif c == 1: r = self.Q == 1
        elif c == 2: r = self.D == 0
        elif c == 3: r = self.DF == 1
        else: r = bool(self.ef(c - 3, t))
        if n == 8:
            return None                                        # SKP
        return r if n < 8 else not r

    def _long(self, n):
        R, P = self.R, self.P
        if n == 4:
            return                                             # NOP
        c = n & 3
        if n in (0x5, 0x6, 0x7, 0x8, 0xC, 0xD, 0xE, 0xF):     # long skips
            if n == 0x8: skip = True
            elif n == 0xC: skip = self.IE == 1
            else:
                cond = {1: self.Q == 1, 2: self.D == 0, 3: self.DF == 1}[c]
                skip = (not cond) if n < 8 else cond
            if skip:
                R[P] = (R[P] + 2) & 0xFFFF
            return
        hi_b = self._rd(R[P]); lo_b = self._rd(R[P] + 1)
        if c == 0: cond = True
        elif c == 1: cond = self.Q == 1
        elif c == 2: cond = self.D == 0
        else: cond = self.DF == 1
        if n >= 8:
            cond = not cond
        if cond:
            R[P] = (hi_b << 8) | lo_b
        else:
            R[P] = (R[P] + 2) & 0xFFFF

    def _op7(self, n):
        R, X = self.R, self.X
        m = lambda: self._rd(R[X])
        if n in (0, 1):                                        # RET, DIS
            v = m(); R[X] = (R[X] + 1) & 0xFFFF
            self.X, self.P = v >> 4, v & 15
            self.IE = 1 if n == 0 else 0
        elif n == 2:
            self.D = m(); R[X] = (R[X] + 1) & 0xFFFF           # LDXA
        elif n == 3:
            self._wr(R[X], self.D); R[X] = (R[X] - 1) & 0xFFFF # STXD
        elif n == 4: self._add(m(), self.D, self.DF)           # ADC
        elif n == 5: self._sub(m(), self.D, self.DF)           # SDB
        elif n == 6:                                           # SHRC
            c = self.D & 1; self.D = (self.D >> 1) | (self.DF << 7); self.DF = c
        elif n == 7: self._sub(self.D, m(), self.DF)           # SMB
        elif n == 8: self._wr(R[X], self.T)                    # SAV
        elif n == 9:                                           # MARK
            self.T = (self.X << 4) | self.P
            self._wr(R[2], self.T); self.X = self.P
            R[2] = (R[2] - 1) & 0xFFFF
        elif n == 0xA: self._setq(0)                           # REQ
        elif n == 0xB: self._setq(1)                           # SEQ
        elif n == 0xC: self._add(self._fetch(), self.D, self.DF)   # ADCI
        elif n == 0xD: self._sub(self._fetch(), self.D, self.DF)   # SDBI
        elif n == 0xE:                                         # SHLC
            c = self.D >> 7; self.D = ((self.D << 1) | self.DF) & 0xFF; self.DF = c
        else: self._sub(self.D, self._fetch(), self.DF)        # SMBI

    def _opF(self, n):
        R, X = self.R, self.X
        if n == 0: self.D = self._rd(R[X])                     # LDX
        elif n == 1: self.D |= self._rd(R[X])                  # OR
        elif n == 2: self.D &= self._rd(R[X])                  # AND
        elif n == 3: self.D ^= self._rd(R[X])                  # XOR
        elif n == 4: self._add(self._rd(R[X]), self.D, 0)      # ADD
        elif n == 5: self._sub(self._rd(R[X]), self.D, 1)      # SD
        elif n == 6: self.DF = self.D & 1; self.D >>= 1        # SHR
        elif n == 7: self._sub(self.D, self._rd(R[X]), 1)      # SM
        elif n == 8: self.D = self._fetch()                    # LDI
        elif n == 9: self.D |= self._fetch()                   # ORI
        elif n == 0xA: self.D &= self._fetch()                 # ANI
        elif n == 0xB: self.D ^= self._fetch()                 # XRI
        elif n == 0xC: self._add(self._fetch(), self.D, 0)     # ADI
        elif n == 0xD: self._sub(self._fetch(), self.D, 1)     # SDI
        elif n == 0xE: self.DF = self.D >> 7; self.D = (self.D << 1) & 0xFF   # SHL
        else: self._sub(self.D, self._fetch(), 1)              # SMI

    def _add(self, a, b, c):
        s = a + b + c
        self.D, self.DF = s & 0xFF, s >> 8

    def _sub(self, a, b, nb):
        """a - b - (1 - nb): on the 1802, DF is the inverted borrow (1 = none)."""
        s = a - b - (1 - nb)
        self.D, self.DF = s & 0xFF, 1 if s >= 0 else 0

    def run(self, until_us=None, max_cycles=None, stop=None):
        """Step until a time, a cycle budget, IDL, or stop(cpu) is true."""
        while True:
            if until_us is not None and self.t_us >= until_us:
                return 'time'
            if max_cycles is not None and self.cycles >= max_cycles:
                return 'cycles'
            if stop is not None and stop(self):
                return 'stop'
            try:
                self.step()
            except Halted:
                return 'idle'

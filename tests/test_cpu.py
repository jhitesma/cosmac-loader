"""Spot checks of the 1802 simulator against the data sheet."""
from cosmac_loader.sim1802 import CPU


def run(code, steps=None, setup=None):
    c = CPU()
    c.load(0, bytes(code))
    c.reset()
    if setup:
        setup(c)
    for _ in range(steps or len(code)):
        c.step()
    return c


def test_reset_state():
    c = CPU()
    assert (c.P, c.X, c.R[0], c.Q, c.IE) == (0, 0, 0, 0, 1)


def test_add_carry_and_subtract_borrow():
    c = CPU(); c.reset(); c.D = 0xF0; c._add(0x20, c.D, 0)
    assert (c.D, c.DF) == (0x10, 1)
    c = run([0xF8, 0x05, 0xFF, 0x07], steps=2)          # LDI 5; SMI 7 -> FE, borrow
    assert (c.D, c.DF) == (0xFE, 0)
    c = run([0xF8, 0x07, 0xFD, 0x09], steps=2)          # LDI 7; SDI 9 -> 2, no borrow
    assert (c.D, c.DF) == (0x02, 1)


def test_shifts():
    c = run([0xF8, 0x81, 0xFE], steps=2)                # SHL
    assert (c.D, c.DF) == (0x02, 1)
    c = run([0xF8, 0x81, 0xF6], steps=2)                # SHR
    assert (c.D, c.DF) == (0x40, 1)
    c = run([0xF8, 0x80, 0xFE, 0x7E], steps=3)          # SHL then SHLC pulls DF in
    assert (c.D, c.DF) == (0x01, 0)


def test_short_branch_stays_in_page_and_long_branch_costs_three_cycles():
    c = run([0x30, 0x10], steps=1)
    assert c.R[0] == 0x0010 and c.cycles == 2
    c = run([0xC0, 0x12, 0x34], steps=1)
    assert c.R[0] == 0x1234 and c.cycles == 3


def test_long_skips():
    c = run([0xF8, 0x00, 0xCE], steps=2)                # LDI 0; LSZ skips 2
    assert c.R[0] == 0x0005
    c = run([0xF8, 0x01, 0xCE], steps=2)
    assert c.R[0] == 0x0003


def test_ef_branches_follow_the_pin():
    c = run([0x35, 0x40], steps=1, setup=lambda c: setattr(c, 'ef', lambda n, t: n == 2))
    assert c.R[0] == 0x0040                            # B2 taken when /EF2 is low
    c = run([0x3D, 0x40], steps=1, setup=lambda c: setattr(c, 'ef', lambda n, t: n == 2))
    assert c.R[0] == 0x0002                            # BN2 not taken


def test_mark_and_ret():
    # MARK stores T = X,P (here 50) at R2, sets X = P and moves R2 down
    code = [0xF8, 0x80, 0xA2, 0xE5, 0x79]              # LDI 80; PLO R2; SEX 5; MARK
    c = run(code, steps=4)
    assert c.mem[0x80] == 0x50 and c.X == 0 and c.R[2] == 0x7F


def test_sep_switches_program_counter():
    c = run([0xF8, 0x20, 0xA3, 0xD3], steps=3)
    assert c.P == 3 and c.R[3] == 0x0020

"""The firmware's bit timing must match the waveform the simulator is tested with."""
import os
import shutil
import subprocess

import pytest

from conftest import ROOT
from cosmac_loader import core

CXX = shutil.which('g++') or shutil.which('c++')


@pytest.fixture(scope='module')
def wire_bin(tmp_path_factory):
    if not CXX:
        pytest.skip('no C++ compiler')
    out = tmp_path_factory.mktemp('fw') / 'fw_wire_test'
    subprocess.run([CXX, '-std=c++11', '-Wall', '-Wextra', '-Werror', '-o', str(out),
                    os.path.join(ROOT, 'tests', 'fw_wire_test.cpp')], check=True)
    return str(out)


def levels(events):
    """Line state over time, ignoring repeated states and ordering within an instant."""
    state, out = None, []
    by_t = {}
    for t, c, d in events:
        by_t[t] = (c, d)                     # the last change at an instant wins
    for t in sorted(by_t):
        if by_t[t] != state:
            state = by_t[t]
            out.append((t, *state))
    return out


@pytest.mark.parametrize('data', [b'\x00', b'\xff', b'\xa5\x3c', bytes(range(0, 256, 17))])
def test_firmware_matches_simulated_waveform(wire_bin, data):
    tm = core.Timing(179, 537, 0)
    r = subprocess.run([wire_bin, str(tm.phase_us), str(tm.gap_us)] + [f'{b:02X}' for b in data],
                       check=True, capture_output=True, text=True)
    fw = [tuple(int(x) for x in line.split()) for line in r.stdout.splitlines()]
    fw = [(t, bool(c), bool(d)) for t, c, d in fw]
    py, _ = core.waveform(data, tm)
    assert levels([(0, False, False)] + fw) == levels([(0, False, False)] + py)


@pytest.mark.parametrize('with_payload', [False, True])
def test_sketch_compiles_against_stub(tmp_path, with_payload):
    """Catches C++ mistakes without arduino-cli; `make fw` does the real AVR build."""
    if not CXX:
        pytest.skip('no C++ compiler')
    src = tmp_path / 'sketch'
    shutil.copytree(os.path.join(ROOT, 'firmware', 'cosmac_loader'), src)
    (src / 'payload.h').unlink(missing_ok=True)
    if with_payload:
        from cosmac_loader.cli import main
        main(['sketch', '--host', 'avi-elf-ii', os.path.join(ROOT, 'examples', 'qblink.hex'),
              '--out', str(src / 'payload.h')])
    main_cpp = tmp_path / 'main.cpp'
    main_cpp.write_text('#include <Arduino.h>\n#include "sketch/cosmac_loader.ino"\n'
                        'int main() { setup(); loop(); return 0; }\n')
    subprocess.run([CXX, '-std=c++11', '-Wall', '-Wextra', '-Werror', '-x', 'c++',
                    '-I', os.path.join(ROOT, 'tests', 'arduino_stub'), '-I', str(src),
                    '-o', str(tmp_path / 'a.out'), str(main_cpp)], check=True)

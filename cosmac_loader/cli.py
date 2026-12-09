"""cosmac-load: put programs into a COSMAC 1802 machine over two wires.

  cosmac-load hosts                           list host profiles
  cosmac-load keyin  --host H                 the bootstrap to key in
  cosmac-load plan   --host H FILE...         what would be sent, and how long it takes
  cosmac-load sim    --host H FILE...         run the whole load in the 1802 simulator
  cosmac-load send   --host H --port P FILE...  load through the Arduino bridge
  cosmac-load sketch --host H FILE...         write payload.h: the bridge loads on its own

FILE is Intel HEX (.hex), a cosmac-color-life rom.json, a .bin (loaded at
0000) or FILE@ORG for a binary at a hex address.  Several files may be given.
"""
import argparse
import math
import sys
import time

from . import core, images, __version__


def _int(s):
    return int(s, 0) if s.lower().startswith('0x') else int(s, 16)


def _common(p, files=True):
    p.add_argument('--host', required=True, help='host profile (see `cosmac-load hosts`)')
    p.add_argument('--clock', type=float, help='CPU clock in MHz, if not the profile\'s')
    p.add_argument('--ram-top', type=_int, help='last RAM address (hex), RAM assumed from 0000')
    p.add_argument('--clock-ef', type=int, choices=[1, 2, 3, 4], help='EF line for the clock')
    p.add_argument('--data-ef', type=int, choices=[1, 2, 3, 4], help='EF line for the data')
    p.add_argument('--stage2-at', type=_int, help='where stage 2 goes (hex); default top of RAM')
    if files:
        p.add_argument('files', nargs='+', metavar='FILE')
        p.add_argument('--run', type=_int, metavar='ADDR',
                       help='start the program at ADDR (hex) when loaded; default: stop with Q on')
        p.add_argument('--resident', action='store_true',
                       help='stage 2 is already in RAM (battery backup): skip sending it')
        p.add_argument('--slow', type=float, default=1.0,
                       help='multiply the wire timing (e.g. 2 for long wires or a slow clock)')


def _host(a):
    return core.load_host(a.host, int(a.clock * 1e6) if a.clock else None,
                          a.ram_top, a.clock_ef, a.data_ef)


def _prepare(a):
    h = _host(a)
    segs = images.merge([images.read_image(f) for f in a.files])
    if not segs:
        raise SystemExit('nothing to load')
    core.check_program(h, segs)
    at = core.place_stage2(h, segs, a.stage2_at)
    org, s2 = core.stage2(h, at)
    recs = core.records(segs, a.run)
    tm = core.timing(h, a.slow)
    return h, segs, org, s2, recs, tm


# ------------------------------------------------------------- commands ----
def cmd_hosts(a):
    for n in core.host_names():
        h = core.load_host(n)
        print(f'{n:18} {h.title}')
        print(f'{"":18} {h.clock_hz/1e6:.2f} MHz, RAM to {h.ram_top:04X}, '
              f'{h.entry}, clock /EF{h.clock_ef}, data /EF{h.data_ef}')


def keyin_text(h, org, s2, resident=False):
    boot = core.bootstrap(h, org, len(s2))
    out = [f'Bootstrap for {h.title}', f'stage 2: {len(s2)} bytes at {org:04X}-{org+len(s2)-1:04X}', '']
    if resident:
        out += ['Stage 2 is resident: key in just these 3 bytes at 0000:',
                f'  C0 {org >> 8:02X} {org & 0xFF:02X}      (LBR {org:04X})', '']
    else:
        out.append(f'Key in these {len(boot)} bytes at 0000:')
        if h.entry == 'toggles':
            for i, b in enumerate(boot):
                out.append(f'  {i:04X}  {b:02X}  {b >> 4:04b} {b & 15:04b}')
        else:
            for i in range(0, len(boot), 8):
                out.append(f'  {i:04X}  ' + ' '.join(f'{b:02X}' for b in boot[i:i + 8]))
        out.append('')
    out.append('Steps:')
    out += [f'  {i}. {s}' for i, s in enumerate(h.keyin, 1)]
    out += ['', 'Wiring:'] + [f'  {w}' for w in h.wiring]
    if h.notes:
        out += ['', 'Notes:'] + [f'  - {n}' for n in h.notes]
    return '\n'.join(out)


def cmd_keyin(a):
    h = _host(a)
    at = core.place_stage2(h, [], a.stage2_at)
    org, s2 = core.stage2(h, at)
    print(keyin_text(h, org, s2, a.resident))


def cmd_plan(a):
    h, segs, org, s2, recs, tm = _prepare(a)
    print(f'host     {h.title}, {h.clock_hz/1e6:.3f} MHz')
    for s, d in segs:
        print(f'program  {s:04X}-{s+len(d)-1:04X}  {len(d)} bytes')
    print(f'stage 2  {org:04X}-{org+len(s2)-1:04X}  {len(s2)} bytes'
          + ('  (resident: not sent)' if a.resident else ''))
    print(f'finish   ' + (f'run at {a.run:04X}' if a.run is not None else 'Q on when every checksum matches'))
    print(f'timing   phase {tm.phase_us} us, gap {tm.gap_us} us, {tm.byte_us()/1000:.2f} ms a byte')
    n2 = 0 if a.resident else len(s2)
    print(f'wire     {n2 + len(recs)} bytes, about {tm.estimate_s(n2, len(recs)):.1f} s')


def cmd_sim(a):
    from .simulate import simulate
    h, segs, org, s2, recs, tm = _prepare(a)
    r = simulate(h, segs, a.run, a.stage2_at, a.slow, a.resident)
    print(f'{"OK" if r.ok else "FAILED"}: {r.detail} '
          f'(stage 2 at {r.stage2_at:04X}, wire time {r.t_send_end_us/1e6:.2f} s)')
    return 0 if r.ok else 1


def cmd_send(a):
    from .link import Bridge
    h, segs, org, s2, recs, tm = _prepare(a)
    print(f'opening {a.port} ...')
    br = Bridge(a.port)
    br.timing(tm)
    print(f'bridge ready (protocol {br.version}); lines idle.\n')
    print(keyin_text(h, org, s2, a.resident))
    input('\nKey in the bootstrap above, start it, then press Enter here... ')

    def bar(done, total):
        print(f'\r  {done}/{total} bytes', end='', flush=True)
    t0 = time.time()
    if not a.resident:
        print('stage 2:')
        br.send(s2, tm, bar)
        print()
        # stage 2 needs a moment to start before the first record; W takes
        # whole ms, so round up
        br.wait_ms(max(1, -(-tm.settle_us // 1000)))
    # stage 2 keeps Q off while it loads and D4 is pulled up, so a 1 here
    # means no Q wire
    q_wired = not br.q()
    print('program:')
    br.send(recs, tm, bar)
    print(f'\nsent in {time.time() - t0:.1f} s')
    if a.run is not None:
        print(f'stage 2 jumps to {a.run:04X} if every checksum matched '
              '(Q blinks instead if one did not).')
    elif q_wired:
        # long enough to see stage 2's slow blink toggle (see core.q_watch_s)
        time.sleep(0.2)
        samples = []
        for _ in range(math.ceil(core.q_watch_s(h) / 0.25)):
            samples.append(br.q()); time.sleep(0.25)
        if all(samples):
            print('Q is on: every checksum matched. RESET, then RUN.')
        elif any(samples):
            print('Q is blinking: a checksum did not match. Check the wiring, or retry with --slow 2.')
            return 1
        else:
            print('Q stayed off: the loader did not finish. Check the wiring and EF lines.')
            return 1
    else:
        print('Q on = every checksum matched (blinking = an error). Then RESET, RUN.')
    br.close()
    return 0


def cmd_sketch(a):
    h, segs, org, s2, recs, tm = _prepare(a)
    stream = (b'' if a.resident else s2)
    lines = [
        '// Generated by cosmac-load sketch: do not edit.',
        f'// host {h.name}; program ' + ', '.join(f'{s:04X}-{s+len(d)-1:04X}' for s, d in segs),
        f'// stage 2 at {org:04X} ({"resident, not sent" if a.resident else f"{len(s2)} bytes"}); '
        + (f'runs at {a.run:04X}' if a.run is not None else 'ends with Q on'),
        '// Bootstrap to key in:',
    ]
    if not a.resident:
        boot = core.bootstrap(h, org, len(s2))
        for i in range(0, len(boot), 8):
            lines.append(f'//   {i:04X}  ' + ' '.join(f'{b:02X}' for b in boot[i:i + 8]))
    else:
        lines.append(f'//   0000  C0 {org >> 8:02X} {org & 0xFF:02X}')
    lines += [
        '#define PAYLOAD 1',
        f'#define PAYLOAD_PHASE_US {tm.phase_us}',
        f'#define PAYLOAD_GAP_US {tm.gap_us}',
        f'#define PAYLOAD_SETTLE_MS {max(1, -(-tm.settle_us // 1000))}',
        f'#define PAYLOAD_STAGE2_LEN {len(stream)}',
        f'const uint8_t PAYLOAD_DATA[{len(stream) + len(recs)}] PROGMEM = {{',
    ]
    data = stream + recs
    for i in range(0, len(data), 16):
        lines.append('  ' + ', '.join(f'0x{b:02X}' for b in data[i:i + 16]) + ',')
    lines.append('};')
    with open(a.out, 'w') as f:
        f.write('\n'.join(lines) + '\n')
    print(f'wrote {a.out}: {len(data)} bytes; flash firmware/cosmac_loader, then press the '
          'button on D5 (or send G over serial) to load.')


def cmd_asm(a):
    from .asm1802 import assemble
    with open(a.source) as f:
        out, syms, listing = assemble(f.read())
    segs, run = [], None
    for addr in sorted(out):
        if segs and segs[-1][0] + len(segs[-1][1]) == addr:
            segs[-1][1].append(out[addr])
        else:
            segs.append([addr, bytearray([out[addr]])])
    images.write_ihex([(s, bytes(d)) for s, d in segs], a.out)
    print(f'{a.out}: ' + ', '.join(f'{s:04X}-{s+len(d)-1:04X}' for s, d in segs))


def main(argv=None):
    p = argparse.ArgumentParser(prog='cosmac-load', description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--version', action='version', version=__version__)
    sub = p.add_subparsers(dest='cmd', required=True)
    sub.add_parser('hosts', help='list host profiles')
    s = sub.add_parser('keyin', help='print the bootstrap to key in'); _common(s, files=False)
    s.add_argument('--resident', action='store_true', help='stage 2 is already in RAM')
    s = sub.add_parser('plan', help='show what would be sent'); _common(s)
    s = sub.add_parser('sim', help='run the load in the simulator'); _common(s)
    s = sub.add_parser('send', help='load through the Arduino bridge'); _common(s)
    s.add_argument('--port', required=True, help='serial port, e.g. /dev/tty.usbserial-1410 or COM3')
    s = sub.add_parser('sketch', help='write payload.h for a self-contained bridge'); _common(s)
    s.add_argument('--out', default='firmware/cosmac_loader/payload.h')
    s = sub.add_parser('asm', help='assemble 1802 source to Intel HEX')
    s.add_argument('source'); s.add_argument('out')
    a = p.parse_args(argv)
    return globals()['cmd_' + a.cmd](a) or 0


if __name__ == '__main__':
    sys.exit(main())

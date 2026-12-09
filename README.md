# cosmac-loader

Load programs into a COSMAC 1802 machine from a PC, through an Arduino, over
two wires. You key in a 34-byte bootstrap once. The tool then sends a small
resident loader, followed by your program from any 1802 assembler's Intel HEX
(or a raw binary, or a cosmac-color-life `rom.json`). The Q LED says whether
every checksum matched.

No expansion cards and no changes to the computer: the two wires go to two
free `/EF` inputs on the 1802.

| Host profile      | Machine                                   | Entry      | Default lines        |
|-------------------|-------------------------------------------|------------|----------------------|
| `pe-elf`          | COSMAC Elf (Popular Electronics, 1976)    | toggles    | clock /EF2, data /EF3 |
| `avi-elf-ii`      | AVI ELF II Rev D (Netronics ELF II repro) | hex keypad | clock /EF2, data /EF3 |
| `membership-card` | 1802 Membership Card (unconfirmed lines)  | toggles    | clock /EF2, data /EF1 |

Other machines need a profile in `hosts/` (a short JSON file), or command-line overrides
(`--clock`, `--ram-top`, `--clock-ef`, `--data-ef`).

The lines are only defaults. Any two different `/EF` lines work, so a
bridge that has to use others (say, a card on the ELF II bus that reaches
/EF1 and /EF3) just needs `--clock-ef 1 --data-ef 3`, or the same choice
on the web page. The bootstrap, stage 2 and the printed wiring all follow
the choice. In a profile's `wiring` and `notes`, `@CLK@`/`@DAT@` and
`@CLKPIN@`/`@DATPIN@` stand for the chosen lines and their 1802 pins.

## Hardware status

| Host | Status |
|------|--------|
| AVI ELF II | **Works.** First real load on 2026-12-04: an Arduino Uno with 1.2 kΩ resistors on /EF2 and /EF3, no Q wire, default timing. The bootstrap, stage 2 and `--run 0` loaded and started a 31-byte hex counter. `--resident` and larger loads (LIFE-0) are not confirmed on hardware yet. |
| PE Elf | Untested on real hardware; simulator only. |
| Membership Card | Untested on real hardware; simulator only. |

Loading from the web page (below) works on the AVI ELF II with the same Uno
(confirmed 2026-12-07). Flashing the firmware from the page is tested only
against a fake bootloader so far.

## How it works

```
 PC ── USB ── Arduino ──D2──1k──▶ /EF (clock)  ┐
                       ──D3──1k──▶ /EF (data)   ├─ 1802
                       ──GND─────  ground       │
                       ◀─D4─────── Q (optional) ┘
```

1. **Bootstrap** (`loader/bootstrap.asm`, 34 bytes, keyed in at 0000). It
   receives stage 2 into the top of RAM and jumps to it.
2. **Stage 2** (`loader/stage2.asm`, 113 bytes, sent by the PC). It reads
   records: load N bytes at an address, with a checksum; run at an address;
   or end. When it ends, Q on means every checksum matched and a blinking Q
   means one didn't. A bad load is never run.
3. **Your program** is sent as records. Several files can go in one load.

Bits are clocked by the Arduino, so the transfer does not depend on matching
baud rates: the 1802 waits for each clock edge. The default timing is
derived from the host's clock and has a 2× margin, which the tests check. At
1.79 MHz a byte takes 3.4 ms, so 1.6 KB loads in about 6 s.

The wire protocol and record format are in [docs/PROTOCOL.md](docs/PROTOCOL.md).

## Quick start

On the computer the Arduino is plugged into:

```sh
pip3 install pyserial
bin/cosmac-load hosts
bin/cosmac-load keyin --host avi-elf-ii          # the 34 bytes, steps and wiring
```

Flash `firmware/cosmac_loader` to a 5 V Arduino (Nano, Uno, Pro Mini 5 V,
Leonardo) with the Arduino IDE or `make upload PORT=...`. Wire it as
`keyin` shows, then:

```sh
bin/cosmac-load send --host avi-elf-ii --port /dev/cu.usbserial-1410 program.hex
```

The tool opens the port, which puts the lines in their idle state, then
prints the bootstrap and waits. Key in the bootstrap, start it, and press
Enter. If Q is wired to D4, the tool reads the result itself.

Useful options:

- `--run 0000` starts the program as soon as it is loaded, exactly as if
  from reset (P = 0, X = 0, R0 = start).
- `--resident` is for hosts that keep RAM when powered off (the AVI ELF II's
  battery backup). Stage 2 is still in place, so you only key in
  `C0 hh ll` (a long branch to it) and the tool skips sending it.
- `--slow 2` doubles the timing, for long wires or a doubtful clock.
- `--stage2-at ADDR` and `--ram-top ADDR` move stage 2 or set the RAM size.

To check a load without hardware first, use `plan` and `sim`:

```sh
bin/cosmac-load plan --host pe-elf examples/qblink.hex
bin/cosmac-load sim  --host pe-elf examples/qblink.hex --run 0
```

### From the browser, with no command line

[jhitesma.github.io/cosmac-loader](https://jhitesma.github.io/cosmac-loader/)
does what `send` does, through Web Serial. That needs Chrome, Edge or Opera on
a desktop computer; other browsers get the key-in pages only.

- **The landing page** says what the project is and links to the rest, with
  an overview of how it works for someone new to it.
- **Key in a program** shows any program (paste hex, or open Intel HEX, a
  binary or a `rom.json`) as large cells with addresses and switch patterns,
  to key in by hand. It needs no loader hardware at all.
- **Load with an Arduino** takes a program and the same options as the CLI
  (run address, resident, slow, EF lines, RAM top, stage 2 address, clock).
  Connect to the bridge Arduino, key in the bootstrap it shows, and press
  Send. With Q wired to D4 it reports the checksum result. Under it,
  **Flash the bridge firmware** writes the prebuilt firmware to an Uno or
  Nano (new or old bootloader) and checks it; use the Arduino IDE or
  `make upload` for other boards.
- **Bootstrap & wiring** shows the bootstrap for each host in large print,
  readable from a few feet away, with switch patterns, the steps, the wiring
  (a diagram for the chosen lines), and both loader listings. The clock and
  data `/EF` lines are chosen here or on the Load page, per host, and change
  everything shown.

The colours are Solarized, light or dark (following the system, or the
Theme button).

On both key-in pages, press Space after keying in each byte: it is marked
done and the next one is ringed, so you keep your place (← steps back, and
a byte can be tapped to jump to it). **Read back** (or the R key), on the Bootstrap and Key in a
program pages, says each byte aloud from the ringed one on ("address, zero,
zero, one, A … F, eight"), moving the ring as it goes, with a pause you
choose between bytes, so you can step through memory on the machine and
check it by ear. Addresses are two digits when the whole program is below
0100, four otherwise. Addresses can be left out (they are then said only at the
start and where they jump), and letters can be phonetic (Alfa, Bravo …).
Files never leave the browser.

`make site` builds the page into `build/site/` from `loader/*.asm`, `site/`
and (with arduino-cli) the firmware; `python3 -m http.server -d build/site`
serves it at localhost, where Web Serial works too. The Pages workflow
publishes it from `main`.

### Without a PC

`cosmac-load sketch --host H FILE...` writes `firmware/cosmac_loader/payload.h`.
Flash the sketch with it and the Arduino carries the program on its own:
press a button wired from D5 to GND (or send `G` over serial) to load it. The
bootstrap bytes are in the header's comments.

### LIFE-0 from cosmac-color-life

```sh
bin/cosmac-load send --host avi-elf-ii --port /dev/cu.usbserial-1410 \
    ../cosmac-color-life/build/cdp1861/rom.json
```

(`make rom` in cosmac-color-life writes `rom.json`.) LIFE-0 uses RAM up to
0FFF, so the ELF II needs at least 4 KB. It shows its picture through the
ELF II's on-board 1861. According to the ELF II schematic, that needs J9/J10
on pins 1–2 (1861 EFx to /EF1) and J11/J12 on pins 1–2 (N0 to DISP ON);
otherwise LIFE can hang in its display interrupt. Q toggles once per
generation while it runs.

## Hosts

**AVI ELF II.** Set the RAM jumpers to 32 KB if you can: stage 2 then sits
at 7F8F–7FFF, out of the way. Nothing else may drive /EF2 or /EF3 while
loading (a Hyperboard or cassette card might).

The easiest place to connect is an empty expansion slot (P1–P5 are wired in
parallel):

| Arduino | Bus pin | Signal |
|---------|---------|--------|
| D2 → 1k | 70 | /EF2 (clock) |
| D3 → 1k | 74 | /EF3 (data) |
| GND | 82 (or 80, 5, 7) | ground |
| D4 (optional) | 18 | Q |

In the even-numbered row, counting holes up from the bottom of the slot:
GND is at holes 3 and 4, /EF4 at 5, /EF3 at **7** and /EF2 at **9**. Holes 6
and 8 are N0 and N1, which the CPU drives, so don't land on them. A single
Dupont pin is not gripped well by the edge socket: solder to the slot's
pins on the underside, or use a prototyping card. Any series resistor from
about 470 Ω to 2.2 kΩ works; RN3's 22 kΩ pull-ups on the EF lines still give
a clean low.

**PE Elf (256 bytes).** Stage 2 takes 008F–00FF, so programs can use
0000–008E (143 bytes). Pass `--ram-top` if your Elf has more memory. EF4
is the INPUT button; EF1–EF3 are free on the original design. `keyin` prints
each byte as switch positions.

**Membership Card.** The EF lines and RAM layout depend on the revision and
jumpers. Check the schematic before wiring and override as needed.

**3.3 V boards** (ESP32, RP2040) can run the firmware, but their 3.3 V high
is not a reliable high for the 1802's 5 V CMOS inputs. Put a 74HCT buffer,
powered from 5 V, in between (set `INVERT` in the sketch if it inverts).

## Development

Open the repository in its dev container (VS Code Dev Containers or
Codespaces). It includes Python with pytest and pyserial, g++, Node,
arduino-cli with the AVR core, and Claude Code.

```sh
make test     # simulator, loader, image and firmware-timing tests
make demo     # a whole load for every host profile, in the simulator
make fw       # build the firmware (FQBN=arduino:avr:nano by default)
make site     # the key-in page, into build/site
make tools    # toolchain versions
```

USB devices don't reach the container (on macOS at all; on Windows only through
`usbipd`), so run `send` and `upload` on the host itself. Everything else works
in the container.

**Windows:** `.gitattributes` keeps every file LF, which the container's shell
scripts need. A checkout made before that file existed still has CRLF files. Fix
it once, then use *Dev Containers: Rebuild Container*:

```sh
git pull
git rm -rq --cached .
git reset --hard
```

To load from Windows itself, use a virtual environment in the repo. A system-wide
Python under `C:\PythonXY` usually can't be written to without admin rights. In
Git Bash:

```sh
python -m venv .venv
source .venv/Scripts/activate      # PowerShell: .venv\Scripts\Activate.ps1
pip install pyserial pytest
python bin/cosmac-load send --host avi-elf-ii --port COM3 program.hex
```

Device Manager shows the COM port under *Ports (COM & LPT)*.

Layout:

```
loader/           bootstrap.asm, stage2.asm (assembled per host by the tool)
cosmac_loader/    the tool: core.py (hosts, assembly, records, timing, waveform),
                  sim1802.py (cycle-counted 1802), simulate.py, images.py,
                  link.py (bridge serial protocol), cli.py, asm1802.py
hosts/            host profiles
firmware/         cosmac_loader/ Arduino bridge (wire.h is the bit timing)
tests/            pytest; fw_wire_test.cpp checks the firmware's timing
                  against the waveform the simulator uses
examples/         qblink.asm: a Q blinker that fits a 256-byte Elf
site/             the web pages (index, program, load, bootstrap .html, one
                  style.css and app.js), program.js (readers), loader.js
                  (the send path and the bridge, over Web Serial), stk500.js
                  (flashes the firmware), readback.js (speaks the bytes);
                  cosmac_loader/site.py writes data.js: the listings and byte
                  templates
docs/PROTOCOL.md  wire, record and bridge protocols
```

The assembler is `asm1802.py` from cosmac-color-life.

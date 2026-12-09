# cosmac-loader

This repo loads programs into COSMAC 1802 machines (PE Elf, AVI ELF II,
Membership Card) over two `/EF` lines driven by an Arduino. Pieces:

- a keyed bootstrap (`loader/bootstrap.asm`)
- a resident stage 2 (`loader/stage2.asm`)
- the PC tool (`cosmac_loader/`, run as `bin/cosmac-load`)
- the Arduino bridge (`firmware/cosmac_loader/`)

The user's own hosts: the original PE Elf, the AVI ELF II reproduction
(32 KB RAM with battery backup) and an 1802 Membership Card. The sibling
repos are cosmac-color-life (LIFE ROMs, `rom.json`) and its cosmac-vdp card.

## Commands

- `make test` runs pytest: the 1802 simulator, end-to-end loads for every
  host, the timing margin, image readers, and the firmware's bit timing
  (compiled on the host from `wire.h`). Run it before every commit; CI also
  builds the firmware for nano, uno and leonardo.
- `make demo` loads the example in the simulator for every host.
- `make fw` builds the firmware with arduino-cli (`FQBN=`).
  `make upload PORT=` flashes it.
- `make site` builds the web page (GitHub Pages) into `build/site` from
  `site/`, the loader sources and (with arduino-cli) the firmware.
  `tests/test_site.py` checks it against the tool and runs the Node tests.
- `make tools` prints toolchain versions. Tools found missing go into
  `.devcontainer/`, not just installed by hand.

## Rules that matter

- Any change to `loader/*.asm` is done only when the end-to-end and timing
  tests pass. Stage 2 must stay inside one page (short branches).
- The bootstrap is keyed by hand, on toggle switches for the Elf. Every byte
  costs the user, so keep it small; it is 34 bytes now. `test_loader.py`
  pins its layout.
- The wire waveform is defined once in `core.waveform`.
  `firmware/cosmac_loader/wire.h` must match it, and `tests/test_firmware.py`
  checks that.
- Timing defaults (`PHASE_INSTR`, `GAP_INSTR`, `SETTLE_INSTR` in
  `core.py`) keep a 2× margin. `test_timing.py` must pass at half of them.
- `site/loader.js` is a port of the send path (`core.records`, timing,
  stage-2 placement, `link.Bridge`, `cli.cmd_send`). Change both together;
  `test_site.py` compares them byte for byte. The page takes the bootstrap
  and stage 2 as byte templates made from `loader/*.asm` at build time.
  Its listings are rows of (offset, length, source line) filled in by the
  page, so they follow the chosen EF lines and placement.
- The EF lines are a user choice, not a property of the machine: anything
  that names them (profile `wiring`/`notes`, page text) uses `@CLK@`/`@DAT@`
  (`@CLKPIN@`/`@DATPIN@` for pins), filled in by `core.ef_text` and its port
  in `loader.js`.
- Comments explain why (the reason, the constraint, what goes wrong
  otherwise), never what the next line does. The loader `.asm` comments
  are shown on the web page, so they are user documentation too.
- Changing the record format or the bridge commands means bumping
  `PROTOCOL` in both `link.py` and the sketch, and updating
  `docs/PROTOCOL.md`.
- Real hardware: only the AVI ELF II has been tested (2026-12-04, full
  bootstrap and `--run`; `--resident` not yet confirmed). Keep README's
  "Hardware status" table current, and say "untested" for the PE Elf and
  the Membership Card until they have been.

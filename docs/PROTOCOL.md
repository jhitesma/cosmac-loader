# cosmac-loader protocols

## 1. Wire (Arduino → 1802)

There are two lines, each into an 1802 `/EF` input. Both are active low:

| Line  | Asserted (low) means      | Released (high) means   |
|-------|---------------------------|-------------------------|
| clock | data is valid: sample it  | idle; data may change   |
| data  | a 1 bit                   | a 0 bit                 |

Bytes are sent MSB first. Each bit goes like this:

```
data   ══╳════════════════════╳══ next bit
clock  ───────┐          ┌──────
              └──────────┘
         |phase|  phase  |
```

1. Set data, with the clock released, and wait one phase.
2. Assert the clock and wait one phase. The 1802 samples data here.
3. Release the clock.

After the 8th bit, wait an extra gap. After stage 2's last byte, wait a
longer settle time while stage 2 starts.

The 1802 waits for each level (released, then asserted), so the Arduino sets
the pace. The only requirement is that each phase outlasts the loader's
longest path between two waits. Defaults, in 1802 instruction times
(16 clocks):

| | instructions | at 1.79 MHz | worst path in the loader |
|---|---|---|---|
| phase  | 20  | 179 µs | about 8 |
| gap    | 60  | 537 µs | about 22 (store, checksum, count) |
| settle | 200 | 1.8 ms | about 30 (bootstrap exit, stage-2 setup) |

`tests/test_timing.py` loads at half these values at 1.0–4.0 MHz.

## 2. Bootstrap

The bootstrap is 34 bytes, keyed in at 0000 and run from reset. It receives
`LEN` bytes into `DEST`, then does `LBR DEST`. Each host gets its own copy:
`DEST`, `LEN` and the EF branch opcodes are patched in, so always print it
with `cosmac-load keyin --host H` (with the same `--ram-top`, `--clock-ef`,
`--data-ef` and `--stage2-at` you will load with).

## 3. Records (stage 2)

| Record | Bytes | Meaning |
|---|---|---|
| load | `01 AH AL NH NL d0 … d(N-1) S` | store N (1–65535) bytes at A; S = (d0 + … + d(N-1)) mod 256 |
| run  | `02 AH AL` | if no checksum failed: X = 0, R0 = A, SEP R0 (the reset state, apart from IE and the other registers); otherwise blink Q |
| end  | `03` | Q on if no checksum failed, otherwise blink Q |

Any other type byte is treated as `03`. Stage 2 is 113 bytes and must sit
within one 256-byte page. Its registers are R0 and R2–R9.

## 4. Bridge (PC → Arduino, USB serial 115200 8N1)

| Command | Arguments | Reply |
|---|---|---|
| `I` | none | line `cosmac-loader 1` |
| `T` | phase µs (u16 LE), gap µs (u16 LE) | `K` |
| `D` | n (1–64), n bytes | `K` once all n bytes are on the wire (`E` on a bad count or a timeout) |
| `W` | ms (u16 LE) | `K` after waiting with the lines idle |
| `Q` | none | `1` or `0`: the Q-sense pin (D4, pulled up, so it reads `1` when not wired) |
| `G` | none | sends the built-in payload (only when built with `payload.h`) |

Opening the port resets most Arduinos. The tool waits 2 s, then checks `I`.

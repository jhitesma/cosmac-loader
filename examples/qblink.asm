; Q blinker: the classic first program.  Q (and the Q LED) changes about
; every 1.8 s at 1.79 MHz (65,280 passes of a 3-instruction loop).
; 15 bytes at 0000, so it fits in a 256-byte Elf.
        .org 0x0000
START:  SEQ
        LDI 0x00
        PHI R1
DLY1:   DEC R1
        GHI R1
        BNZ DLY1
        REQ
DLY2:   DEC R1
        GHI R1
        BNZ DLY2
        BR START

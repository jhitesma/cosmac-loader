; =====================================================================
;  cosmac-loader STAGE 2: the resident loader, sent by the bootstrap
;
;  The bootstrap can only fill one block of up to 255 bytes and has no
;  error check, because every byte of it is keyed by hand.  Stage 2 is
;  sent over the wire, so it can afford records, 16-bit lengths and
;  checksums.  It is assembled by the tool at ORG for each host, at the
;  top of RAM where programs rarely go, and it must sit in one page so
;  that short branches (2 bytes, not 3) work everywhere in it.
;  Same two-wire bit protocol as the bootstrap.  Reads records:
;
;    01 AH AL NH NL d0 .. d(N-1) SUM   load N bytes (N = 1..65535) at A;
;                                      SUM = low byte of d0 + .. + d(N-1)
;    02 AH AL                          run at A, as if from reset (P = 0,
;                                      X = 0, R0 = A) if no error was seen
;    03                                end: Q on = every checksum matched
;    anything else                     treated as 03
;
;  On a checksum error the loader stops at the next 02 or 03 and blinks Q
;  (on and off for about 1.8 s each at 1.8 MHz) instead, so a bad load is
;  visible on the machine itself even with no wire back to the host.
;
;  Registers: R2 -> SCR (X = 2)  R3 load pointer  R4 count  R5.0 shifter
;             R6 main PC  R7 get-byte PC  R8.0 error flag  R9.0 checksum
;             R0 run address
; =====================================================================

        .org ORG
; Arrives from the bootstrap with P = 0.  Main runs on R6 so that R0 is
; free for the 02 record's jump.  Stage 2 sits in one page, so one high
; byte serves R6, R7 and R2.
ENTRY:  LDI HIGH(MAIN)
        PHI R6
        PHI R7
        PHI R2
        LDI LOW(MAIN)
        PLO R6
        LDI LOW(GETB)
        PLO R7
        LDI LOW(SCR)
        PLO R2
        SEX R2
        SEP R6

; ---- get a byte: SEP R7, returns it in D -------------------------------
; A SEP subroutine costs nothing to call and needs no stack.  It returns
; with SEP R6 *before* GETB, so R7 is left pointing at GETB for next time.
; The bits arrive as in the bootstrap: a marker bit in R5, and the clock
; seen high, then low, once per bit.
GRET:   SEP R6
GETB:   LDI 1
        PLO R5
GBIT:   B@CLK@ GBIT
GWAIT:  BN@CLK@ GWAIT
        GLO R5
        SHL
        BN@DAT@ GZERO
        ORI 1
GZERO:  PLO R5
        BNF GBIT
        BR GRET

; ---- main ----------------------------------------------------------------
; Q stays off while loading.  The host reads it (if wired) to see that
; the loader is running.
MAIN:   LDI 0
        PLO R8
        REQ
CMD:    SEP R7
        XRI 1
        BZ LOAD
        XRI 3                   ; (type ^ 1) ^ 3 = type ^ 2: zero for 02
        BZ RUN
; Anything but 01 or 02 ends the load, so a garbled record type can't
; leave the loader reading forever.  The result goes on Q because every
; machine we know of has an LED there: steady for success, blinking for a bad
; checksum, readable with no wire back to the host.
DONE:   GLO R8
        BNZ BLINK
        SEQ
HALT:   BR HALT

; Toggle Q about every 65536 x 3 instructions (core.BLINK_INSTR): slow
; enough to see.  R4 is free once the load is over.
BLINK:  DEC R4
        GLO R4
        BNZ BLINK
        GHI R4
        BNZ BLINK
        BQ BOFF
        SEQ
        BR BLINK
BOFF:   REQ
        BR BLINK

LOAD:   SEP R7
        PHI R3
        SEP R7
        PLO R3
        SEP R7
        PHI R4
        SEP R7
        PLO R4
        LDI 0
        PLO R9
LBYTE:  SEP R7
        STR R2                  ; ADD reads M(X), so park it in SCR
        STR R3
        INC R3
        GLO R9
        ADD
        PLO R9
        DEC R4
        GLO R4
        BNZ LBYTE
        GHI R4
        BNZ LBYTE
        SEP R7
        STR R2
        GLO R9
        XOR
        BZ CMD
        PLO R8                  ; D is not 0 here: it is the error flag
        BR CMD                  ; the host is still sending: keep in step

RUN:    SEP R7
        PHI R0
        SEP R7
        PLO R0
        GLO R8
        BNZ BLINK               ; never run a bad image
        SEX R0                  ; programs expect reset state: X = P = 0
        SEP R0

SCR:    .db 0

; =====================================================================
;  cosmac-loader  STAGE 2  --  resident loader, sent by the bootstrap
;
;  Assembled by the tool at ORG for each host (it must sit in one page).
;  Same two-wire bit protocol as the bootstrap.  Reads records:
;
;    01 AH AL NH NL d0 .. d(N-1) SUM   load N bytes (N = 1..65535) at A;
;                                      SUM = low byte of d0 + .. + d(N-1)
;    02 AH AL                          run at A, as if from reset (P = 0,
;                                      X = 0, R0 = A), unless an error was seen
;    03                                end: Q on = every checksum matched
;    anything else                     treated as 03
;
;  On a checksum error the loader stops at the next 02 or 03 and blinks Q
;  (about once a second at 1.8 MHz) instead.
;
;  Registers: R2 -> SCR (X = 2)  R3 load pointer  R4 count  R5.0 shifter
;             R6 main PC  R7 get-byte PC  R8.0 error flag  R9.0 checksum
;             R0 run address
; =====================================================================

        .org ORG
ENTRY:  LDI HIGH(MAIN)          ; arrive with P = 0 from the bootstrap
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
        SEP R6                  ; main runs on R6 so R0 is free for 02

; ---- get a byte: SEP R7, returns it in D (R7 re-armed at GETB) -----------
GRET:   SEP R6
GETB:   LDI 1                   ; sentinel bit
        PLO R5
GBIT:   B@CLK@ GBIT             ; wait for clock released
GWAIT:  BN@CLK@ GWAIT           ; wait for clock asserted
        GLO R5
        SHL
        BN@DAT@ GZERO
        ORI 1
GZERO:  PLO R5
        BNF GBIT
        BR GRET                 ; D = the byte

; ---- main ----------------------------------------------------------------
MAIN:   LDI 0
        PLO R8                  ; no errors yet
        REQ
CMD:    SEP R7                  ; record type
        XRI 1
        BZ LOAD
        XRI 3                   ; (type ^ 1) ^ 3 = type ^ 2
        BZ RUN
DONE:   GLO R8                  ; 03 (or anything else): report
        BNZ BLINK
        SEQ                     ; all good: Q on, stop here
HALT:   BR HALT

BLINK:  DEC R4                  ; 65536 x 5 instructions between toggles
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
        PLO R3                  ; R3 = address
        SEP R7
        PHI R4
        SEP R7
        PLO R4                  ; R4 = count
        LDI 0
        PLO R9                  ; checksum
LBYTE:  SEP R7
        STR R2                  ; SCR = byte (for ADD)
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
        SEP R7                  ; sender's checksum
        STR R2
        GLO R9
        XOR
        BZ CMD                  ; matched
        PLO R8                  ; remember the error (D is not 0)
        BR CMD

RUN:    SEP R7
        PHI R0
        SEP R7
        PLO R0
        GLO R8
        BNZ BLINK               ; never run a bad image
        SEX R0                  ; X = 0, P = 0, R0 = start, Q off
        SEP R0

SCR:    .db 0

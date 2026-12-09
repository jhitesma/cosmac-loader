; =====================================================================
;  cosmac-loader BOOTSTRAP: keyed in by hand at 0000
;
;  Its only job is to bring in stage 2, the real loader, so that what you
;  key in by hand stays as short as possible: 34 bytes.  It receives LEN
;  bytes over two EF lines into DEST, then jumps there.  The tool fills in
;  these symbols and the EF numbers; `cosmac-load keyin --host NAME`
;  prints the result.
;
;    DEST  where stage 2 goes (must be at or above 0022)
;    LEN   stage-2 length, 1..255
;    @CLK@ EF line used as the clock (1-4), active low
;    @DAT@ EF line used as the data  (1-4), active low: low = 1 bit
;
;  Wire protocol, per bit, MSB first:
;    host sets DATA while CLOCK is released (high),
;    host asserts CLOCK (low), the 1802 samples DATA,
;    host releases CLOCK.
;  EF lines are the only inputs every 1802 machine has free without extra
;  hardware, and a clock line lets the host set the pace: the loader works
;  at any 1802 clock speed with no timing loops of its own.
;
;  Runs straight out of reset (P = 0, X = 0, R0 = PC), so no setup has to
;  be keyed in before it.
; =====================================================================

        .org 0x0000
BOOT:   LDI HIGH(DEST)
        PHI R3
        LDI LOW(DEST)
        PLO R3
        LDI LEN
        PLO R4                  ; LEN <= 255: only R4.0 is tested

; Each byte starts as a single 1 bit in R5.  After eight shifts that
; marker falls out into DF, which ends the byte without a bit counter.
BYTE:   LDI 1
        PLO R5

; Wait for the clock to go high, then low.  It may still be low from the
; last bit, and waiting for high first counts each pulse only once.
BIT:    B@CLK@ BIT
WAIT:   BN@CLK@ WAIT
        GLO R5
        SHL
        BN@DAT@ ZERO            ; active low, like the EF inputs: low is a 1
        ORI 1
ZERO:   PLO R5
        BNF BIT
        STR R3                  ; PLO left the byte in D: no GLO needed
        INC R3
        DEC R4
        GLO R4
        BNZ BYTE

; A long branch, because stage 2 is usually in another page (the top of
; RAM) and a short branch can only reach this one.
        LBR DEST

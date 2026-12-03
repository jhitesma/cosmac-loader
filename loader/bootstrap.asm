; =====================================================================
;  cosmac-loader  BOOTSTRAP  --  keyed in by hand at 0000
;
;  Receives LEN bytes (the stage-2 loader) over two EF lines into DEST,
;  then jumps there.  34 bytes.  The tool fills in these symbols and the
;  EF numbers; `cosmac-load keyin --host NAME` prints the result.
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
;  Runs straight out of reset: P = 0, X = 0, R0 = PC.
; =====================================================================

        .org 0x0000
BOOT:   LDI HIGH(DEST)
        PHI R3
        LDI LOW(DEST)
        PLO R3                  ; R3 -> where bytes go
        LDI LEN
        PLO R4                  ; R4.0 = bytes to receive
BYTE:   LDI 1                   ; sentinel bit: falls into DF after 8 shifts
        PLO R5
BIT:    B@CLK@ BIT              ; wait for clock released
WAIT:   BN@CLK@ WAIT            ; wait for clock asserted
        GLO R5
        SHL                     ; shift in a 0
        BN@DAT@ ZERO
        ORI 1                   ; data asserted (low) = 1
ZERO:   PLO R5
        BNF BIT                 ; sentinel not out yet: next bit
        STR R3                  ; D still holds the byte
        INC R3
        DEC R4
        GLO R4
        BNZ BYTE
        LBR DEST                ; run stage 2

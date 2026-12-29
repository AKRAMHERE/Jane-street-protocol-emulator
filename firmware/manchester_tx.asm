; Manchester transmitter, IEEE 802.3 convention: a 1 is low then high, a 0 is high then low.
; Most significant bit first. Every bit has an edge in the middle.
;
;   manchester_tx   sends the byte in r0 on POUT bit MAN_BIT
;                   clobbers r0 (shifted out) and r2 (bit counter)
;
; The program that includes this file must define:
;     .equ MAN_BIT,  0        the POUT bit that carries the signal
;     .equ MAN_HALF, 30       cycles per half bit, 8 to 256 (30 = 1 Mbit/s at 60 MHz)
; The line is low after reset and stays low until the first call. The first bit of a
; message should be a 0 (for example a 0x55 sync byte), so that the receiver sees an
; edge at the start of the bit. After the last call the line stays at the level of the
; last bit; to return it to low after exactly half a bit, run:  wait 5  then  clrb POUT, MAN_BIT
;
; Timing, counted in CPU cycles (WAIT n takes exactly n cycles):
;   Both paths of every bit have the same length, so the middle edge and the first edge
;   of the next bit are always on the same instruction offset: every edge is a whole
;   number of half bits from the first one, whatever the data is.
;   bits 1 to 7 (loop):  SHL 1 + BC 1 + SETB/CLRB 1 + wait (MAN_HALF-1)
;                        + CLRB/SETB 1 + JMP/NOP 1 + wait (MAN_HALF-5) + DJNZ 1 = 2 * MAN_HALF
;   bit 8 (peeled):      the same first half, then wait (MAN_HALF-7) and RET. RET, the caller's
;                        "ldi r0, x" and CALL, and the "ldi r2, 7" below take the 7 cycles that
;                        the loop-back would have taken, so back-to-back calls with only an
;                        ldi between them are exactly continuous.
; The smallest allowed MAN_HALF is 8 (16 cycles per bit, 3.75 Mbit/s). A wait of 0 would
; silently take 1 cycle, so a smaller value gives a wrong waveform.

manchester_tx:
        ldi  r2, 7
mt_loop:
        shl  r0                     ; carry = next bit, most significant first
        bc   mt_one
        setb POUT, MAN_BIT          ; a 0: high first
        wait MAN_HALF-1
        clrb POUT, MAN_BIT          ; ... then low (middle edge)
        jmp  mt_tail
mt_one:
        clrb POUT, MAN_BIT          ; a 1: low first
        wait MAN_HALF-1
        setb POUT, MAN_BIT          ; ... then high (middle edge)
        nop                         ; same length as the 'jmp' on the zero path
mt_tail:
        wait MAN_HALF-5
        djnz r2, mt_loop

        shl  r0                     ; the eighth bit, leaving through RET
        bc   mt_last_one
        setb POUT, MAN_BIT
        wait MAN_HALF-1
        clrb POUT, MAN_BIT
        wait MAN_HALF-7
        ret
mt_last_one:
        clrb POUT, MAN_BIT
        wait MAN_HALF-1
        setb POUT, MAN_BIT
        wait MAN_HALF-7
        ret

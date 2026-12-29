; Probe: one Manchester byte at 6 cycles per bit (10 Mbit/s at 60 MHz, half bit = 3 cycles).
; This is the Ethernet 10BASE-T bit rate. It is a feasibility test, not a library routine.
;
; It writes the whole POUT register, so the signal is on uo[7] (the most significant bit of
; the data byte, shifted out) and uo[6:0] show junk while it runs.
;
;   r0 = the byte, r5 = the same byte inverted. Per bit:
;     out POUT, r5   first half: the inverted bit  (visible from the next cycle)
;     shl r5
;     nop            spare slot
;     out POUT, r0   second half: the bit itself, 3 cycles after the first change
;     shl r0
;     djnz r2        6 cycles in all, so the next bit starts exactly 6 cycles later

        ldi  r0, 0x55               ; the data: 01010101
        ldi  r5, 0xAA               ; the same data inverted
        ldi  r2, 8
fast_loop:
        out  POUT, r5
        shl  r5
        nop
        out  POUT, r0
        shl  r0
        djnz r2, fast_loop
        halt

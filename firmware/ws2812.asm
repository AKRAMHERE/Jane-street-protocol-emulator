; WS2812 / NeoPixel LED transmitter: one data wire, 800 kbit/s, 24 bits per LED.
; A 0 is a short high pulse and a 1 is a long high pulse; every bit lasts the same time.
;
;   ws2812_byte    sends the byte in r0 on POUT bit WS_BIT, most significant bit first
;                  clobbers r0 (shifted out) and r2 (bit counter)
;   ws2812_latch   holds the line low for about 300 microseconds so the LEDs show the data
;                  clobbers r2
;
; One LED takes three bytes in the order green, red, blue. Call ws2812_byte once per byte
; (with only an "ldi r0, x" between calls), then ws2812_latch after the last LED.
;
; The program that includes this file must define the pin and the timing (cycles at 60 MHz):
;     .equ WS_BIT,  0         the POUT bit that carries the signal
;     .equ WS_TBIT, 75        whole bit, 1.25 us
;     .equ WS_T0H,  20        high time of a 0 bit, 0.33 us
;     .equ WS_T1H,  48        high time of a 1 bit, 0.80 us
; Datasheets of different WS2812 versions give different limits, so check these against
; the part in use. The values above fit the classic WS2812B limits (0.4 us +-150 ns for a 0
; and 0.8 us +-150 ns for a 1) and the newer 220 to 380 ns limit for the high time of a 0.
; Limits of this routine: WS_T0H >= 2, WS_T1H >= 2, WS_TBIT - WS_T0H >= 6, WS_TBIT - WS_T1H >= 5,
; and every wait below at most 255. (A wait of 0 would silently take 1 cycle.)

; Timing, counted in CPU cycles (WAIT n takes exactly n cycles):
;   The rising edge is on the same instruction offset in every bit, so the bit period is
;   exactly WS_TBIT whatever the data is. Both paths below add up to 75 cycles:
;   a 0:  SHL 1 + BC 1 + SETB 1 + wait (WS_T0H-1) + CLRB 1 + wait (WS_TBIT-WS_T0H-5) + JMP 1 + DJNZ 1
;   a 1:  SHL 1 + BC 1 + SETB 1 + wait (WS_T1H-1) + CLRB 1 + wait (WS_TBIT-WS_T1H-4)         + DJNZ 1
;   RET, the caller's ldi and CALL, and the "ldi r2, 8" add 4 cycles to the low time after
;   the last bit of a byte: 31 instead of 27 for a 1, which is inside the +-150 ns (9 cycle) limit.

ws2812_byte:
        ldi  r2, 8
ws_bit:
        shl  r0                     ; carry = next bit
        bc   ws_one
        setb POUT, WS_BIT
        wait WS_T0H-1
        clrb POUT, WS_BIT           ; a 0: short pulse
        wait WS_TBIT-WS_T0H-5
        jmp  ws_next
ws_one:
        setb POUT, WS_BIT
        wait WS_T1H-1
        clrb POUT, WS_BIT           ; a 1: long pulse
        wait WS_TBIT-WS_T1H-4
ws_next:
        djnz r2, ws_bit
        ret

ws2812_latch:
        ldi  r2, 71
ws_latch_wait:
        wait 255
        djnz r2, ws_latch_wait      ; 71 * 256 = 18176 cycles, 303 us
        ret

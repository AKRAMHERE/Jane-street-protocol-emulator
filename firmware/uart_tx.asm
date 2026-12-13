; UART transmitter, 115200 baud, 8 data bits, no parity, 1 stop bit (8N1).
; Assumes the 60 MHz clock: 521 cycles per bit (520.83 exactly, 0.03% fast).
;
;   uart_tx   sends the byte in r0 on POUT bit TX_BIT, least significant bit first
;             clobbers r0 (shifted out) and r2 (bit counter)
;
; The program that includes this file must define the pin:  .equ TX_BIT, 0
; and set the line idle-high once at the start:  setb POUT, TX_BIT
; (POUT resets to 0, so the line is low until that first instruction runs).
;
; Timing, counted in CPU cycles (WAIT n takes exactly n cycles):
;   Every pin change is on the same instruction offset in every bit, so the
;   edges are exactly 521 cycles apart whatever the data is.
;   data bit loop:  SHR 1 + BC 1 + SETB/CLRB 1 + JMP/NOP 1 + 516 wait + DJNZ 1 = 521
;   start bit:      CLRB, then 518 cycles of wait, so the first data bit's pin
;                   change lands 521 cycles after the start edge
;   stop bit:       two NOPs after the last DJNZ line the SETB up 521 cycles
;                   after the last data edge; the tail wait keeps the line high
;                   a full 521 cycles before RET, so back-to-back calls are legal

uart_tx:
        ldi  r2, 8
        clrb POUT, TX_BIT           ; start bit
        wait 255
        wait 255
        wait 8                      ; 518 cycles

uart_tx_bit:
        shr  r0                     ; carry = next data bit
        bc   uart_tx_one
        clrb POUT, TX_BIT
        jmp  uart_tx_wait
uart_tx_one:
        setb POUT, TX_BIT
        nop                         ; same length as the 'jmp' on the zero path
uart_tx_wait:
        wait 255
        wait 255
        wait 6                      ; 516 cycles
        djnz r2, uart_tx_bit

        nop
        nop
        setb POUT, TX_BIT           ; stop bit
        wait 255
        wait 255
        wait 9                      ; 519 cycles, then RET makes 521
        ret

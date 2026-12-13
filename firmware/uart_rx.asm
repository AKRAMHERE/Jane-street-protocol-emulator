; UART receiver, 115200 baud 8N1 at 60 MHz, 521 cycles per bit (same as uart_tx).
;
; Call:    call uart_rx
; Returns: r0 = received byte
;          C  = 0 if the stop bit was high, 1 if it was low (framing error or break)
; Uses:    r0, r1, r2 (r2 is 0 on return). The caller must define the pin first:
;              .equ RX_BIT, 0              ; bit of PIN_IN that carries the RX line
;
; How it works
;   1. Wait until the line is high (idle), then until it goes low (start edge).
;   2. Wait half a bit and look again. If the line is high the low was a glitch:
;      go back to step 1.
;   3. Wait one and a half bits from the start edge, then sample once every 521
;      cycles, in the middle of each data bit (least significant bit first).
;   4. Sample the stop bit in its middle and return. The return comes in the middle
;      of the stop bit, so the next call can start a new frame right away.
;
; Timing (S = cycle of the SKIPB that first sees the line low; the edge came at S or S-1):
;      mid start bit   S + 260
;      data bit k      S + 780 + 521 * k      (k = 0 to 7)
;      stop bit        S + 4948
; SKIPB takes 1 cycle when it skips, so the skipped instruction costs nothing.

uart_rx:        ldi  r1, 0x80                   ; value that sets bit 7 of the byte
                ldi  r0, 0
                ldi  r2, 8                      ; data bits to receive
uart_rx_idle:   skipb PIN_IN, RX_BIT, 1         ; line high? then skip the jump
                jmp  uart_rx_idle               ; still low: look again
uart_rx_start:  skipb PIN_IN, RX_BIT, 0         ; line low (start edge)? then skip the jump
                jmp  uart_rx_start
                wait 255                        ; half a bit after the edge
                wait 4
                skipb PIN_IN, RX_BIT, 0         ; still low in the middle of the start bit?
                jmp  uart_rx_idle               ; no: it was a glitch, start over
                wait 255                        ; wait until the middle of data bit 0
                wait 255
                wait 8

uart_rx_bit:    shr  r0                         ; make room at the top
                skipb PIN_IN, RX_BIT, 1         ; sample. High: skip the jump and set the bit
                jmp  uart_rx_join               ; low: 2 cycles on both paths
                or   r0, r1
uart_rx_join:   wait 255
                wait 255
                wait 7
                djnz r2, uart_rx_bit

                nop                             ; lines the stop-bit sample up with the grid
                skipb PIN_IN, RX_BIT, 1         ; stop bit high?
                jmp  uart_rx_err
                cmp  r2, r2                     ; C = 0 (r2 is 0)
                ret
uart_rx_err:    cmp  r2, r1                     ; 0 - 0x80 borrows: C = 1
                ret

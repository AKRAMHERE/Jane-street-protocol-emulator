; Echo every received byte back on the UART TX pin, 115200 baud.
;   RX line: ui[0]  (bit 0 of PIN_IN)        TX line: uo[0]  (bit 0 of POUT)
;
; Half duplex: while the echo is being sent (10 bit times) a new byte cannot be
; received, so the sender needs a gap of about one frame between bytes.
; A byte with a framing error is dropped.

        .equ RX_BIT, 0
        .equ TX_BIT, 0

        setb POUT, TX_BIT           ; TX idle = high

main:   call uart_rx
        bc   main                   ; framing error: drop it, listen again
        call uart_tx
        jmp  main

        .include "../firmware/uart_rx.asm"
        .include "../firmware/uart_tx.asm"

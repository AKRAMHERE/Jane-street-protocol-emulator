; Print "Hello" and a newline on the UART TX pin (uo[0]) at 115200 baud.

        .equ TX_BIT, 0

        setb POUT, TX_BIT           ; line idle = high
        wait 100                    ; let the receiver see an idle line first

        ldi  r0, 0x48               ; 'H'
        call uart_tx
        ldi  r0, 0x65               ; 'e'
        call uart_tx
        ldi  r0, 0x6C               ; 'l'
        call uart_tx
        ldi  r0, 0x6C               ; 'l'
        call uart_tx
        ldi  r0, 0x6F               ; 'o'
        call uart_tx
        ldi  r0, 0x0A               ; newline
        call uart_tx
        halt

        .include "../firmware/uart_tx.asm"

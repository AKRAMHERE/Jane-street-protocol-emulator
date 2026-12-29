; Send "Hello" and a newline as Manchester code on uo[0] at 1 Mbit/s (60 MHz clock).
; Frame: 0x55 0x55 (sync, starts with a 0 bit), 0xD5 (start marker), then the text.

        .equ MAN_BIT, 0
        .equ MAN_HALF, 30           ; 30 cycles per half bit = 1 Mbit/s

        wait 100                    ; let the receiver see an idle line first
        ldi  r0, 0x55
        call manchester_tx
        ldi  r0, 0x55
        call manchester_tx
        ldi  r0, 0xD5
        call manchester_tx
        ldi  r0, 0x48               ; 'H'
        call manchester_tx
        ldi  r0, 0x65               ; 'e'
        call manchester_tx
        ldi  r0, 0x6C               ; 'l'
        call manchester_tx
        ldi  r0, 0x6C               ; 'l'
        call manchester_tx
        ldi  r0, 0x6F               ; 'o'
        call manchester_tx
        ldi  r0, 0x0A               ; newline
        call manchester_tx
        wait 5                      ; hold the last level for half a bit, then idle low
        clrb POUT, MAN_BIT
        halt

        .include "../firmware/manchester_tx.asm"

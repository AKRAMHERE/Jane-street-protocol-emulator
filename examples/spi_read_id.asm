; Read the 3-byte JEDEC ID of an SPI flash (command 0x9F) at 1 MHz.
; The three ID bytes end up in r5, r6 and r7.
;   SCK uo[1]   MOSI uo[2]   CS (active low) uo[3]   MISO ui[1]

        .equ SCK_BIT,  1
        .equ MOSI_BIT, 2
        .equ CS_BIT,   3
        .equ MISO_BIT, 1
        .equ SPI_W1,   24
        .equ SPI_W2,   26

        setb POUT, CS_BIT           ; chip deselected
        wait 100
        clrb POUT, CS_BIT           ; select
        wait 10                     ; chip select setup time
        ldi  r0, 0x9F              ; JEDEC ID command
        call spi_xfer
        ldi  r0, 0
        call spi_xfer
        mov  r5, r0                 ; manufacturer
        ldi  r0, 0
        call spi_xfer
        mov  r6, r0                 ; memory type
        ldi  r0, 0
        call spi_xfer
        mov  r7, r0                 ; capacity
        wait 10
        setb POUT, CS_BIT           ; deselect
        halt

        .include "../firmware/spi.asm"
